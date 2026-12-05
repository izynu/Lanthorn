---
name: binary-analysis
description: Disassemble, debug, fuzz and triage native code. Use when the task touches binary analysis.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Binary analysis

Disassemble, debug, fuzz and triage native code.

## Tools

| Tool | What it is | Link |
|---|---|---|
| strace | diagnostic, debugging and instructional userspace utility for Linux. | <https://github.com/strace/strace> |
| pwntools | CTF framework and exploit development library. | <https://github.com/Gallopsled/pwntools> |
| syzkaller | is an unsupervised, coverage-guided kernel fuzzer. | <https://github.com/google/syzkaller> |
| radare2 | framework for reverse-engineering and analyzing binaries. | <https://github.com/radare/radare2> |
| Ghidra | is a software reverse engineering (SRE) framework. | <https://github.com/NationalSecurityAgency/ghidra> |
| rr | is a lightweight tool for recording, replaying and debugging execution of applications. | <https://github.com/mozilla/rr> |
| LeakLooker | find open databases - powered by Binaryedge.io | <https://github.com/woj-ciech/LeakLooker> |
| fuzzdb | dictionary of attack patterns and primitives for black-box application fault injection. | <https://github.com/fuzzdb-project/fuzzdb> |
| AFL | is a free software fuzzer maintained by Google. | <https://github.com/google/AFL> |
| pwndbg | exploit development and reverse engineering with GDB made easy. | <https://github.com/pwndbg/pwndbg> |
| GDB PEDA | Python Exploit Development Assistance for GDB. | <https://github.com/longld/peda> |
| atop | ASCII performance monitor. Includes statistics for CPU, memory, disk, swap, network, and processes. | <https://www.atoptool.nl/> |

## Method

1. Name the target and the scope in writing before any action.
2. Start with the least invasive tool that answers the question.
3. Record the exact command and its output for every claim.
4. Escalate only within the authorized scope.

## The skill set

This is one of nine skills that work together. Match the skill to the phase,
and load more than one when the task spans phases:

| Skill | Use it for |
|---|---|
| `security-recon` | Mapping hosts, subdomains and services before testing |
| `web-security-testing` | Injection, XSS, access control, CORS, auth in web apps |
| `network-security` | Ports, services, packet capture, TLS |
| `host-hardening` | Sudo, permissions, rootkits, audit logging on a host |
| `binary-analysis` | Disassembly, debugging, fuzzing native code |
| `payloads-wordlists` | Payload lists, wordlists and exploit references |
| `containers-cloud` | Container and orchestration security |
| `practice-labs` | Deliberately vulnerable apps and CTFs to train on |
| `web-browsing` | Live pages: Obscura to read at scale, Bladebro to interact |
| `security-audit` | The full six-phase audit workflow that ties them together |

A full engagement usually runs **security-recon -> web-security-testing or
network-security -> host-hardening -> binary-analysis**, with the payload and
lab skills on hand throughout, and **security-audit** coordinating. When a page
needs a real browser, go through **web-browsing**.

