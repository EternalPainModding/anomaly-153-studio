# Security Policy

## Supported versions

| Version | Supported |
|---|---|
| `v0.2.x` (`experimental` branch, pre-release) | ✅ |
| `v0.1.x` | ❌ (superseded) |

Anomaly Studio is an early alpha. Security-relevant hardening is continuous, but only the
current `experimental` line receives fixes.

## Reporting a vulnerability

Please **do not open a public issue** for a security problem.

Use GitHub's private vulnerability reporting for this repository
(**Security → Advisories → Report a vulnerability**). If that is unavailable to you, open a
minimal public issue asking for a private channel — without any exploit details.

Please include:

- a description of the issue and its impact,
- the affected version/commit,
- reproduction steps or a proof of concept,
- any suggested mitigation.

You will get an acknowledgement as soon as possible, and credit in the advisory unless you
prefer to stay anonymous.

## Scope

In scope:

- the Python backend (`backend/`, `cli/`) and the served frontend (`frontend/`),
- the HTTP API exposed by the local Studio server,
- archive/export handling and path handling in user-supplied data,
- anything that could write outside the intended directories.

Out of scope:

- vulnerabilities in the game, in Mod Organizer 2, or in any third-party runtime,
- issues that require an already-compromised machine,
- deliberately pointing the tool at unsupported game installs.

## Hardening notes for reviewers

These properties are by design and are worth checking when reviewing a change:

- **Read-only on game data.** The tool reads game archives read-only and never writes into
  the source game tree.
- **Protected directories.** User and game data directories are never modified by the tool
  or by automated agents.
- **Forbidden game tree guard.** A configurable path guard refuses to read, stage or launch
  a designated game tree.
- **Path validation.** User-supplied paths are validated; traversal and system paths are
  rejected.
- **No credentials in the repository.** All keys/tokens live outside the tree; the
  repository is scanned for key, token and private-key material, including the full Git
  history.
- **No telemetry.** The tool performs no analytics or outbound telemetry of its own.

## Local server

The editor serves a local HTTP interface. It is intended for local, single-user use on
`127.0.0.1`. Do not expose it to untrusted networks.
