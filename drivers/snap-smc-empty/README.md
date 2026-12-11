# SnapSMCEmpty

An opt-in, empty AppleSMC compatibility service for virtual boards that publish
no SMC hardware.

`libSMC` selector 2 receives the native 168-byte request and returns status
`0xb8` in the response. On 26A428 this is the SMC key-not-found/end-of-keys
condition that terminates `PLSMCMetricsAgent.getAllKeys`. No key, reading,
sensor, fan, battery or power-management value is fabricated or accepted; all
other selectors and malformed structures fail with `kIOReturnBadArgument`.

The personality should be linked only into profiles that intentionally remove
the stock Apple SMC provider. It is not an AppleSMC hardware emulation.

Qualification:

```sh
python3 tools/test-snap-smc-empty.py
```

On a matching 26A428 build host, stage it with the other run-qualified kexts:

```sh
OUT=build/snap-smc-empty drivers/snap-smc-empty/build.sh
sudo build/kmutil-auxkc.sh OUT.kc \
  path/to/AdrenoX2.kext \
  path/to/SnapSAMHID.kext \
  path/to/SnapintoshQCC2072.kext \
  build/snap-smc-empty/SnapSMCEmpty.kext
```

The `kmutil` host must match the target KDK build. Do not link it into a
profile that retains a real AppleSMC provider. Before deployment, verify on
the stopped guest evidence that neither `AppleSMC` nor `AppleSMCUserClient` is
loaded; a native metaclass collision is a hard admission refusal:

```sh
kextstat | grep -E 'AppleSMC|SnapSMC'
ioreg -r -c AppleSMC -l
```
