---
name: payloads-wordlists
description: Curated payload lists, wordlists and exploit references. Use when the task touches payloads and wordlists.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Payloads and wordlists

Curated payload lists, wordlists and exploit references.

## Tools

| Tool | What it is | Link |
|---|---|---|
| PHP-backdoors | a collection of PHP backdoors. For educational or testing purposes only. | <https://github.com/bartblaze/PHP-backdoors> |
| SecLists | collection of multiple types of lists used during security assessments, collected in one place. | <https://github.com/danielmiessler/SecLists> |
| Probable-Wordlists | sorted by probability originally created for password generation and testing. | <https://github.com/berzerk0/Probable-Wordlists> |
| statistically-likely-usernames | wordlists for creating statistically likely username lists. | <https://github.com/insidetrust/statistically-likely-usernames> |
| CVE Mitre | list of publicly known cybersecurity vulnerabilities. | <https://cve.mitre.org/> |
| CVE Details | CVE security vulnerability advanced database. | <https://www.cvedetails.com/> |
| Exploit DB | CVE compliant archive of public exploits and corresponding vulnerable software. | <https://www.exploit-db.com/> |
| 0day.today | exploits market provides you the possibility to buy/sell zero-day exploits. | <https://0day.today/> |
| sploitus | the exploit and tools database. | <https://sploitus.com/> |
| cxsecurity | free vulnerability database. | <https://cxsecurity.com/exploit/> |
| Vulncode-DB | is a database for vulnerabilities and their corresponding source code if available. | <https://www.vulncode-db.com/> |
| cveapi | free API for CVE data. | <https://cveapi.com/> |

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

