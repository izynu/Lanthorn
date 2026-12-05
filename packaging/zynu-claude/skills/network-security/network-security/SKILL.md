---
name: network-security
description: Assess network exposure and protocol security: ports, services, packet capture, TLS. Use when the task touches network security.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Network and protocol testing

Assess network exposure and protocol security: ports, services, packet capture, TLS.

## Tools

| Tool | What it is | Link |
|---|---|---|
| zmap | is a fast single packet network scanner designed for Internet-wide network surveys. | <https://github.com/zmap/zmap> |
| masscan | is the fastest Internet port scanner, spews SYN packets asynchronously. | <https://github.com/robertdavidgraham/masscan> |
| nmap | is a free and open source (license) utility for network discovery and security auditing. | <https://nmap.org/> |
| hping | is a command-line oriented TCP/IP packet assembler/analyzer. | <http://www.hping.org/> |
| netcat | utility which reads and writes data across network connections, using the TCP/IP protocol. | <http://netcat.sourceforge.net/> |
| tcpdump | is a powerful command-line packet analyzer. | <https://www.tcpdump.org/> |
| tshark | is a tool that allows us to dump and analyze network traffic (wireshark cli). | <https://www.wireshark.org/docs/man-pages/tshark.html> |
| openssl | is a robust, commercial-grade, and full-featured toolkit for the TLS and SSL protocols. | <https://www.openssl.org/> |
| Rust Scan | to find all open ports faster than Nmap. | <https://github.com/RustScan/RustScan> |
| mylg | utility which combines the functions of the different network probes in one diagnostic tool. | <https://github.com/mehrdadrad/mylg> |
| ngrep | is like GNU grep applied to the network layer. | <https://github.com/jpr5/ngrep> |
| sockdump | dump unix domain socket traffic. | <https://github.com/mechpen/sockdump> |
| stenographer | is a packet capture solution which aims to quickly spool all packets to disk. | <https://github.com/google/stenographer> |
| tcpterm | visualize packets in TUI. | <https://github.com/sachaos/tcpterm> |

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

