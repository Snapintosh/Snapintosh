/* SPDX-License-Identifier: MIT */
/*
 * Pure-MIT BSD character tty device (/dev/cu.BLTH) for Surface Pro 11 WCN7850
 * Bluetooth 5.4 over GENI UART14 (0x00A98000, QUP1 SE6, SPI 806).
 *
 * Stock macOS bluetoothd opens /dev/cu.BLTH when boot-arg bt-transport-override=1
 * is set. Uses only standard XNU BSD APIs (cdevsw_add, devfs_make_node, uiomove,
 * termios/IOSSIOSPEED) so zero GPL-2.0-only or private kext ABI code is needed.
 */
#include <kern/clock.h>
#include <kern/thread_call.h>
#include <sys/conf.h>
#include <sys/errno.h>
#include <sys/fcntl.h>
#include <sys/filio.h>
#include <sys/ioctl.h>
#include <sys/param.h>
#include <sys/proc.h>
#include <sys/systm.h>
#include <sys/termios.h>
#include <sys/ttycom.h>
#include <sys/types.h>
#include <sys/uio.h>
struct nameidata;
#include <sys/vnode.h>
#include <miscfs/devfs/devfs.h>

#include "sp11_bt_uart14.h"
#include "sp11_hw_map.h"

/* macOS IOKit IOSSIOSPEED ioctl (_IOW('T', 2, speed_t)). */
#ifndef IOSSIOSPEED
#define IOSSIOSPEED _IOW('T', 2, speed_t)
#endif

#define SP11_BT_TTY_BUF_SIZE 4096u
#define SP11_BT_TTY_BUF_MASK (SP11_BT_TTY_BUF_SIZE - 1u)

struct sp11_bt_tty_ring {
    uint8_t  data[SP11_BT_TTY_BUF_SIZE];
    uint32_t head;
    uint32_t tail;
};

static int g_bt_cdev_major = -1;
static void *g_bt_devfs_node = NULL;
static thread_call_t g_bt_devfs_call = NULL;
static int g_bt_devfs_retries = 0;
static int g_bt_open_count = 0;
static struct termios g_bt_termios;
static struct sp11_bt_baud_plan g_bt_baud;
static struct sp11_bt_tty_ring g_rx_ring;
static struct sp11_bt_tty_ring g_tx_ring;
static uint32_t g_bt_source_clk_hz = SP11_BT_SRC_CLK_3M2_HZ;

static uint32_t ring_avail(const struct sp11_bt_tty_ring *r)
{
    return (r->tail - r->head) & SP11_BT_TTY_BUF_MASK;
}

static uint32_t ring_space(const struct sp11_bt_tty_ring *r)
{
    return (SP11_BT_TTY_BUF_SIZE - 1u) - ring_avail(r);
}

static size_t ring_write(struct sp11_bt_tty_ring *r, const uint8_t *src, size_t len)
{
    uint32_t sp = ring_space(r);
    size_t n = (len < sp) ? len : sp;
    for (size_t i = 0u; i < n; i++) {
        r->data[r->tail] = src[i];
        r->tail = (r->tail + 1u) & SP11_BT_TTY_BUF_MASK;
    }
    return n;
}

static size_t ring_read(struct sp11_bt_tty_ring *r, uint8_t *dst, size_t len)
{
    uint32_t av = ring_avail(r);
    size_t n = (len < av) ? len : av;
    for (size_t i = 0u; i < n; i++) {
        dst[i] = r->data[r->head];
        r->head = (r->head + 1u) & SP11_BT_TTY_BUF_MASK;
    }
    return n;
}

/* Kernel-side feeder called by SP11BtController when UART14 RX FIFO delivers bytes. */
size_t sp11_bt_tty_rx_push(const uint8_t *bytes, size_t len)
{
    if (!bytes || len == 0u)
        return 0u;
    return ring_write(&g_rx_ring, bytes, len);
}

/* Kernel-side drainer called by SP11BtController to flush TX bytes to UART14 TX FIFO. */
size_t sp11_bt_tty_tx_pop(uint8_t *dst, size_t cap)
{
    if (!dst || cap == 0u)
        return 0u;
    return ring_read(&g_tx_ring, dst, cap);
}

static int sp11_bt_open(dev_t dev, int flags, int devtype, struct proc *p)
{
    (void)dev; (void)flags; (void)devtype; (void)p;
    if (g_bt_open_count > 0)
        return EBUSY;
    g_bt_open_count = 1;
    return 0;
}

static int sp11_bt_close(dev_t dev, int flags, int devtype, struct proc *p)
{
    (void)dev; (void)flags; (void)devtype; (void)p;
    g_bt_open_count = 0;
    return 0;
}

static int sp11_bt_read(dev_t dev, struct uio *uio, int ioflag)
{
    (void)dev; (void)ioflag;
    uint8_t tmp[256];
    user_ssize_t resid = uio_resid(uio);
    if (resid <= 0)
        return 0;
    size_t want = ((size_t)resid < sizeof(tmp)) ? (size_t)resid : sizeof(tmp);
    size_t got = ring_read(&g_rx_ring, tmp, want);
    if (got == 0u)
        return (ioflag & IO_NDELAY) ? EAGAIN : 0;
    return uiomove((caddr_t)tmp, (int)got, uio);
}

static int sp11_bt_write(dev_t dev, struct uio *uio, int ioflag)
{
    (void)dev; (void)ioflag;
    uint8_t tmp[256];
    while (uio_resid(uio) > 0) {
        user_ssize_t resid = uio_resid(uio);
        size_t chunk = ((size_t)resid < sizeof(tmp)) ? (size_t)resid : sizeof(tmp);
        if (ring_space(&g_tx_ring) < chunk)
            return EAGAIN;
        int err = uiomove((caddr_t)tmp, (int)chunk, uio);
        if (err != 0)
            return err;
        (void)ring_write(&g_tx_ring, tmp, chunk);
    }
    return 0;
}

static int sp11_bt_ioctl(dev_t dev, u_long cmd, caddr_t data, int fflag, struct proc *p)
{
    (void)dev; (void)fflag; (void)p;
    switch (cmd) {
    case TIOCGETA:
        *(struct termios *)data = g_bt_termios;
        return 0;
    case TIOCSETA:
    case TIOCSETAW:
    case TIOCSETAF:
        g_bt_termios = *(const struct termios *)data;
        return 0;
    case IOSSIOSPEED: {
        speed_t req = *(const speed_t *)data;
        struct sp11_bt_baud_plan plan;
        uint32_t src = (req == SP11_BT_BOOT_BAUD) ? 7372800u : g_bt_source_clk_hz;
        if (sp11_bt_select_baud((uint32_t)req, src, &plan) != SP11_BT_OK)
            return EINVAL;
        g_bt_baud = plan;
        g_bt_termios.c_ispeed = req;
        g_bt_termios.c_ospeed = req;
        return 0;
    }
    case FIONREAD:
        *(int *)data = (int)ring_avail(&g_rx_ring);
        return 0;
    case TIOCSDTR:
    case TIOCCDTR:
    case TIOCEXCL:
    case TIOCNXCL:
    case TIOCFLUSH:
        if (cmd == TIOCFLUSH) {
            g_rx_ring.head = g_rx_ring.tail = 0u;
            g_tx_ring.head = g_tx_ring.tail = 0u;
        }
        return 0;
    default:
        return ENOTTY;
    }
}

static int sp11_bt_select(dev_t dev, int which, void *wql, struct proc *p)
{
    (void)dev; (void)wql; (void)p;
    if (which == FREAD)
        return ring_avail(&g_rx_ring) > 0u ? 1 : 0;
    if (which == FWRITE)
        return ring_space(&g_tx_ring) > 0u ? 1 : 0;
    return 0;
}

static const struct cdevsw g_sp11_bt_cdevsw = {
    .d_open     = sp11_bt_open,
    .d_close    = sp11_bt_close,
    .d_read     = sp11_bt_read,
    .d_write    = sp11_bt_write,
    .d_ioctl    = sp11_bt_ioctl,
    .d_stop     = eno_stop,
    .d_reset    = eno_reset,
    .d_ttys     = NULL,
    .d_select   = sp11_bt_select,
    .d_mmap     = eno_mmap,
    .d_strategy = eno_strat,
    .d_reserved_1 = eno_getc,
    .d_reserved_2 = eno_putc,
    .d_type     = D_TTY,
};

static void sp11_bt_try_publish_devfs(thread_call_param_t p0, thread_call_param_t p1)
{
    (void)p0; (void)p1;
    if (g_bt_cdev_major < 0 || g_bt_devfs_node != NULL)
        return;

    void *node = devfs_make_node(makedev(g_bt_cdev_major, 0), DEVFS_CHAR,
                                 UID_ROOT, GID_WHEEL, 0666, "cu.BLTH");
    if (node != NULL) {
        g_bt_devfs_node = node;
        printf("SP11BtUart14: published /dev/cu.BLTH (major=%d)\n", g_bt_cdev_major);
        return;
    }

    /* devfs_sinit() runs inside vfsinit() shortly after sheng_pmgr_run(); retry boundedly. */
    if (++g_bt_devfs_retries <= 50 && g_bt_devfs_call != NULL) {
        uint64_t deadline = 0;
        clock_interval_to_deadline(50u, 1000000u, &deadline); /* 50 ms */
        thread_call_enter_delayed(g_bt_devfs_call, deadline);
    }
}

int sp11_bt_tty_register(uint32_t source_clk_hz)
{
    if (g_bt_cdev_major >= 0)
        return 0;
    if (source_clk_hz != 0u)
        g_bt_source_clk_hz = source_clk_hz;

    g_rx_ring.head = g_rx_ring.tail = 0u;
    g_tx_ring.head = g_tx_ring.tail = 0u;
    bzero(&g_bt_termios, sizeof(g_bt_termios));
    g_bt_termios.c_cflag = CS8 | CREAD | CLOCAL | CRTSCTS;
    g_bt_termios.c_ispeed = SP11_BT_BOOT_BAUD;
    g_bt_termios.c_ospeed = SP11_BT_BOOT_BAUD;

    int maj = cdevsw_add(-1, &g_sp11_bt_cdevsw);
    if (maj < 0)
        return -1;
    g_bt_cdev_major = maj;
    g_bt_devfs_retries = 0;
    printf("SP11BtUart14: registered cdevsw major=%d for /dev/cu.BLTH (H4 UART14 pure-MIT)\n", maj);

    if (g_bt_devfs_call == NULL)
        g_bt_devfs_call = thread_call_allocate(sp11_bt_try_publish_devfs, NULL);
    /* Defer devfs_make_node until after vfsinit() / devfs_sinit() initializes devfs_root. */
    if (g_bt_devfs_call != NULL) {
        uint64_t deadline = 0;
        clock_interval_to_deadline(250u, 1000000u, &deadline);
        thread_call_enter_delayed(g_bt_devfs_call, deadline);
    }
    return 0;
}

void sp11_bt_tty_unregister(void)
{
    if (g_bt_devfs_call) {
        thread_call_cancel_wait(g_bt_devfs_call);
        thread_call_free(g_bt_devfs_call);
        g_bt_devfs_call = NULL;
    }
    if (g_bt_devfs_node) {
        devfs_remove(g_bt_devfs_node);
        g_bt_devfs_node = NULL;
    }
    if (g_bt_cdev_major >= 0) {
        (void)cdevsw_remove(g_bt_cdev_major, &g_sp11_bt_cdevsw);
        g_bt_cdev_major = -1;
    }
}
