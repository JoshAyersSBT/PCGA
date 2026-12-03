# v0.19.48

Corrects the v0.19.47 portal startup: the Soulbeet TLS proxy module is now mounted alongside server.py in the status container. The v0.19.47 upgrade could fail its HTTPS health check because PCGA mounts server.py as an individual file rather than mounting the whole status directory.

The updater records portal startup logs in its root-only backup directory before rollback. The release retains the v0.19.42/v0.19.43 compatibility, radio and NetBird prerequisites, Soulbeet integration and UI changes described in v0.19.47. A container-layout regression test exercises the missing-module failure and its fix.

Live image startup and end-to-end source authentication still require verification on the appliance.
