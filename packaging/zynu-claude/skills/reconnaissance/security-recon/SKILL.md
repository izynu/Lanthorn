---
name: security-recon
description: Map the attack surface before testing anything: subdomain enumeration, DNS, live hosts, and HTTP fingerprinting. Use when the task touches reconnaissance.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Reconnaissance

Map the attack surface before testing anything: subdomain enumeration, DNS, live hosts, and HTTP fingerprinting.

## Tools

| Tool | What it is | Link |
|---|---|---|
| fierce | is a DNS reconnaissance tool for locating non-contiguous IP space. | <https://github.com/mschwager/fierce> |
| subfinder | is a subdomain discovery tool that discovers valid subdomains for websites. | <https://github.com/subfinder/subfinder> |
| sublist3r | is a fast subdomains enumeration tool for penetration testers. | <https://github.com/aboul3la/Sublist3r> |
| amass | is tool that obtains subdomain names by scraping data sources, crawling web archives, and more. | <https://github.com/OWASP/Amass> |
| gobuster | is a free and open source directory/file & DNS busting tool written in Go. | <https://github.com/OJ/gobuster> |
| Recon-ng | is a full-featured Web Reconnaissance framework written in Python. | <https://github.com/lanmaster53/recon-ng> |
| curl | is a command line tool and library for transferring data with URLs. | <https://curl.haxx.se/> |
| Burp Suite | tool for testing web app security, intercepting proxy to replay, inject, scan and fuzz. | <https://portswigger.net/burp> |
| OWASP Zed Attack Proxy | intercepting proxy to replay, inject, scan and fuzz HTTP requests. | <https://www.owasp.org/index.php/OWASP_Zed_Attack_Proxy_Project> |
| Nikto2 | web server scanner which performs comprehensive tests against web servers for multiple items. | <https://cirt.net/Nikto2> |
| dnsdiag | is a DNS diagnostics and performance measurement tools. | <https://github.com/farrokhi/dnsdiag> |
| namebench | provides personalized DNS server recommendations based on your browsing history. | <https://github.com/google/namebench> |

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

