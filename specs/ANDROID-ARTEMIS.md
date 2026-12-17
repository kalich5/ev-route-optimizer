# Android & ARTEMIS

Android is a fallback only.

Preferred:
- x86-64 VM/server
- Android Emulator
- Android SDK
- ADB
- ARTEMIS MCP

Official repository:
`https://github.com/google/artemis`

Potential apps:
Tesla, IONITY, EnBW, E.ON, ČEZ/Futurego, PRE, Allego, Aral pulse, SMATRICS, OMV, Shell Recharge.

Start with one emulator.

Architecture:
Android Worker → structured request → app → normalized response → provider adapter.

ARTEMIS must be replaceable. Core functionality must work without Android.
