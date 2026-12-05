---
name: practice-labs
description: Deliberately vulnerable apps, CTFs and training platforms. Use when the task touches practice labs.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Practice labs

Deliberately vulnerable apps, CTFs and training platforms.

## Tools

| Tool | What it is | Link |
|---|---|---|
| NRE Labs | learn automation by doing it. Right now, right here, in your browser. | <https://labs.networkreliability.engineering/> |
| DSVW | is a deliberately vulnerable web application written in under 100 lines of code. | <https://github.com/stamparm/DSVW> |
| juicy-ctf | run Capture the Flags and Security Trainings with OWASP Juice Shop. | <https://github.com/iteratec/juicy-ctf> |
| SecurityShepherd | web and mobile application security training platform. | <https://github.com/OWASP/SecurityShepherd> |
| Security Ninjas | open source application security training program. | <https://github.com/opendns/Security_Ninjas_AppSec_Training> |
| hackazon | a modern vulnerable web app. | <https://github.com/rapid7/hackazon> |
| dvna | damn vulnerable NodeJS application. | <https://github.com/appsecco/dvna> |
| Bodhi | is a playground focused on learning the exploitation of client-side web vulnerabilities. | <https://github.com/amolnaik4/bodhi> |
| vulhub | pre-built Vulnerable Environments based on docker-compose. | <https://github.com/vulhub/vulhub> |
| secDevLabs | is a laboratory for learning secure web development in a practical manner. | <https://github.com/globocom/secDevLabs> |
| CORS-vulnerable-Lab | sample vulnerable code and its exploit code. | <https://github.com/incredibleindishell/CORS-vulnerable-Lab> |
| RootTheBox | a Game of Hackers (CTF Scoreboard & Game Manager). | <https://github.com/moloch--/RootTheBox> |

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

