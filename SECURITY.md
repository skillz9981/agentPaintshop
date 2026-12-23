# Security policy

## Reporting a vulnerability

Please don't open a public issue. On this repository's **Security** tab, choose **Report a vulnerability** to send
a private report. Include what happens, the steps to reproduce it, and the spec file if one is involved.
Please don't attach Fenix paint kit files or anything made from them.

This is a personal project maintained in spare time, so there is no guaranteed response time.

## Supported versions

Only the latest version on `main` gets fixes.

## What counts

Specs and images get shared between people, so the scripts treat them as untrusted. Please report any spec or image
that can:

- read, write or delete files outside the folders it should use
- contact a network location
- add its own settings to `livery.cfg`
- run code

A very large image using up memory is a known limit (see Safety in `README.md`).

Problems in Fenix, Microsoft Flight Simulator, Blender or Claude themselves should go to their makers.
