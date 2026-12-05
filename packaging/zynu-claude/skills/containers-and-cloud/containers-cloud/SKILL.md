---
name: containers-cloud
description: Container, orchestration and cloud security. Use when the task touches containers and cloud.
---

<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->

# Containers and cloud

Container, orchestration and cloud security.

## Tools

| Tool | What it is | Link |
|---|---|---|
| docker-bench-security | checks for dozens of common best-practices around deploying Docker. | <https://github.com/docker/docker-bench-security> |
| trivy | vulnerability scanner for containers, suitable for CI. | <https://github.com/aquasecurity/trivy> |
| gvisor | container runtime sandbox. | <https://github.com/google/gvisor> |
| ctop | top-like interface for container metrics. | <https://github.com/bcicen/ctop> |
| Moby | a collaborative project for the container ecosystem to assemble container-based system. | <https://github.com/moby/moby> |
| kong | The Cloud-Native API Gateway. | <https://github.com/Kong/kong> |
| rancher | complete container management platform. | <https://github.com/rancher/rancher> |
| portainer | making Docker management easy. | <https://github.com/portainer/portainer> |
| nginx-proxy | automated nginx proxy for Docker containers using docker-gen. | <https://github.com/jwilder/nginx-proxy> |
| bunkerized-nginx | nginx docker image "secure by default". | <https://github.com/bunkerity/bunkerized-nginx> |
| Harbor | cloud native registry project that stores, signs, and scans content. | <https://goharbor.io/> |
| Houdini | hundreds of offensive and useful docker images for network intrusion. | <https://houdini.secsi.io/> |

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

