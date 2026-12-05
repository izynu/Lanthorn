---
name: host-hardening
description: Audit a Linux/Unix host: sudo, permissions, rootkits, packages, audit logging. Use when the task touches host hardening.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Host hardening and audit

Audit a Linux/Unix host: sudo, permissions, rootkits, packages, audit logging.

## Tools

| Tool | What it is | Link |
|---|---|---|
| Rkhunter | scanner tool for Linux systems that scans backdoors, rootkits and local exploits on your systems. | <https://github.com/installation/rkhunter> |
| OSQuery | is a SQL powered operating system instrumentation, monitoring, and analytics framework. | <https://github.com/osquery/osquery> |
| auditd | provides a way to track security-relevant information on your system. | <https://access.redhat.com/documentation/en-us/red_hat_enterprise_linux/6/html/security_guide/chap-system_auditing> |
| grapheneX | Automated System Hardening Framework. | <https://github.com/grapheneX/grapheneX> |
| DevSec Hardening Framework | Security + DevOps: Automatic Server Hardening. | <https://github.com/dev-sec/> |
| angle-grinder | slice and dice log files on the command line. | <https://github.com/rcoh/angle-grinder> |
| SELinux | provides a flexible Mandatory Access Control (MAC) system built into the Linux kernel. | <https://access.redhat.com/documentation/en-us/red_hat_enterprise_linux/5/html/deployment_guide/ch-selinux> |
| AppArmor | proactively protects the operating system and applications from external or internal threats. | <https://wiki.ubuntu.com/AppArmor> |
| Tiger | is a security tool that can be use both as a security audit and intrusion detection system. | <https://www.nongnu.org/tiger/> |
| lnav | log file navigator with search and automatic refresh. | <https://lnav.org> |
| GoAccess | real-time web log analyzer and interactive viewer that runs in a terminal. | <https://goaccess.io/> |
| Security Onion | Linux distro for intrusion detection, enterprise security monitoring, and log management. | <https://securityonion.net/> |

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

