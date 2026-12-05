---
name: web-security-testing
description: Test a web app or API for injection, XSS, access-control, CORS and authentication flaws. Use when the task touches web application.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Web application testing

Test a web app or API for injection, XSS, access-control, CORS and authentication flaws.

## Tools

| Tool | What it is | Link |
|---|---|---|
| XSStrike | most advanced XSS detection suite. | <https://github.com/s0md3v/XSStrike> |
| Burp Suite | tool for testing web app security, intercepting proxy to replay, inject, scan and fuzz. | <https://portswigger.net/burp> |
| OWASP Zed Attack Proxy | intercepting proxy to replay, inject, scan and fuzz HTTP requests. | <https://www.owasp.org/index.php/OWASP_Zed_Attack_Proxy_Project> |
| mitmproxy | an interactive TLS-capable intercepting HTTP proxy for penetration testers. | <https://mitmproxy.org/> |
| sqlmap | tool that automates the process of detecting and exploiting SQL injection flaws. | <http://sqlmap.org/> |
| cipherli.st | strong ciphers for Apache, Nginx, Lighttpd, and more. | <https://github.com/RaymiiOrg/cipherli.st> |
| WhatWaf | detect and bypass web application firewalls and protection systems. | <https://github.com/Ekultek/WhatWaf> |
| Corsy | CORS misconfiguration scanner. | <https://github.com/s0md3v/Corsy> |
| fuzzdb | dictionary of attack patterns and primitives for black-box application fault injection. | <https://github.com/fuzzdb-project/fuzzdb> |
| beef | the browser exploitation framework project. | <https://github.com/beefproject/beef> |
| Why No HTTPS? | top 100 websites by Alexa rank not automatically redirecting insecure requests. | <https://whynohttps.com/> |
| Security Headers | analyse the HTTP response headers (with rating system to the results). | <https://securityheaders.com/> |
| Sandcat Browser | a penetration-oriented browser with plenty of advanced functionality already built in. | <http://www.syhunt.com/sandcat/> |
| w3af | is a Web Application Attack and Audit Framework. | <http://w3af.org/> |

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

