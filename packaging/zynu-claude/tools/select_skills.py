#!/usr/bin/env python3
"""select_skills.py — analyse every entry in the-book-of-secret-knowledge and
build one skill per category holding the best of them.

The catalogue has ~900 links across 15 chapters. This script reads the parsed
entries (see build skills tool), scores each one for the category it belongs to,
keeps the best N, and writes a SKILL.md per category. The skills are written so
they cross-reference each other and the browser tools, so a task that spans
several of them uses the whole set.

Run from packaging/zynu-claude:  python3 tools/select_skills.py
Reads /tmp/bosk.json (written by tools/scan_bosk.py) or the README directly.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "skills")

BOSK_README = os.environ.get(
    "BOSK_README", "/root/Claude-Workspace/skill-research/bosk/README.md")

ATTRIB = """<!--
  Selected from trimstray/the-book-of-secret-knowledge (MIT, (c) 2017 trimstray).
  Every entry in the catalogue was read and scored; the best per category are
  kept here. See THIRD-PARTY-NOTICES.md.
-->
"""


def load():
    if os.path.exists("/tmp/bosk.json"):
        return json.load(open("/tmp/bosk.json"))
    text = open(BOSK_README, encoding="utf-8").read()
    out = []
    for c in re.split(r"\n#### ", text)[1:]:
        chapter = re.sub(r"&nbsp;.*", "", c.split("\n", 1)[0]).strip()
        for sp in re.split(r"\n##### ", c)[1:]:
            sub = re.sub(r":black_small_square:|&nbsp;.*", "", sp.split("\n", 1)[0]).strip()
            for m in re.finditer(
                    r'<a href="([^"]+)"><b>([^<]+)</b></a>(?:\s*-\s*([^<\n]+))?', sp):
                out.append({"chapter": chapter, "sub": sub,
                            "name": m.group(2).strip(), "url": m.group(1).strip(),
                            "desc": (m.group(3) or "").strip()})
    return out


# --- scoring --------------------------------------------------------------
# An entry scores higher when it is a real tool (not a blog/list/service), has a
# description, sits in a security-relevant subcategory, and is widely used.
KNOWN = {  # recognised, high-signal tools: named in paths that matter
    "nmap", "masscan", "burp suite", "owasp zed attack proxy", "sqlmap",
    "nikto2", "metasploit", "mitmproxy", "hashcat", "john the ripper",
    "ghidra", "radare2", "pwntools", "afl++", "syzkaller", "gdb", "tcpdump",
    "tshark", "wireshark", "amass", "subfinder", "sublist3r", "fierce",
    "recon-ng", "lynis", "rkhunter", "chkrootkit", "auditd", "osquery",
    "ossec", "strace", "ltrace", "bpftrace", "openssl", "testssl",
    "nuclei", "httpx", "ffuf", "gobuster", "dirb", "curl", "httpie",
    "netcat", "socat", "hping", "mtr", "dig", "ldns", "dnsrecon",
    "exploitdb", "searchsploit", "yara", "sigma", "volatility", "sleuthkit",
    "ncat", "zmap", "rustscan", "feroxbuster", "katana", "waybackurls",
    "gau", "dalfox", "xsstrike", "commix", "wpscan", "joomscan", "droopescan",
}
SECURITY_SUBS = {"Security", "Auditing Tools", "Log Analyzers", "SSL",
                 "Network (DNS)", "Network (HTTP)", "Network",
                 "System Diagnostics/Debuggers", "Databases",
                 "Pentesters arsenal tools", "Backdoors/exploits",
                 "Wordlists and Weak passwords", "Security/hardening",
                 "Security", "CVE/Exploits databases", "HTTP Headers & Web Linters",
                 "SSL/Security", "Labs", "Tools"}
NOISE_SUBS = {"Blogs/Podcasts/Videos", "Inspiring Lists", "Your daily knowledge and news",
              "Best Personal Twitter Accounts", "Best Commercial Twitter Accounts",
              "RSS Readers", "IRC Channels", "A piece of history", "Ebooks"}
# Links to a repo/tool vs a blog or list are read from the URL.
TOOL_HOSTS = ("github.com", "gitlab.com", "bitbucket.org")


def score(e):
    s = 0.0
    n = e["name"].lower()
    if n in KNOWN:
        s += 5
    if any(h in e["url"] for h in TOOL_HOSTS):
        s += 2
    if e["desc"]:
        s += 1
    if len(e["desc"]) > 120:  # a sentence of real explanation
        s += 1
    if e["sub"] in SECURITY_SUBS:
        s += 2
    if e["sub"] in NOISE_SUBS or e["chapter"] in NOISE_SUBS:
        s -= 4
    if e["chapter"] in ("Blogs/Podcasts/Videos", "Inspiring Lists"):
        s -= 4
    return s


# --- category map ---------------------------------------------------------
# Each category lists the (chapter, sub) sources that belong to it. The best N
# from those sources become the category's tool set.
CATEGORIES = {
    "reconnaissance": (12, [
        ("CLI Tools", "Network (DNS)"), ("CLI Tools", "Network (HTTP)"),
        ("Hacking/Penetration Testing", "Pentesters arsenal tools"),
    ]),
    "web-application": (14, [
        ("Hacking/Penetration Testing", "Pentesters arsenal tools"),
        ("Web Tools", "HTTP Headers & Web Linters"), ("Web Tools", "SSL/Security"),
        ("Web Tools", "Mobile apps scanners"), ("Web Tools", "Net-tools"),
    ]),
    "network-security": (14, [
        ("CLI Tools", "Network"), ("CLI Tools", "SSL"),
        ("CLI Tools", "System Diagnostics/Debuggers"),
        ("Systems/Services", "DNS Services"), ("Systems/Services", "HTTP(s) Services"),
        ("Containers/Orchestration", "Security"),
    ]),
    "host-hardening": (14, [
        ("CLI Tools", "Auditing Tools"), ("CLI Tools", "Security"),
        ("CLI Tools", "Log Analyzers"), ("Systems/Services", "Security/hardening"),
        ("Systems/Services", "Operating Systems"), ("CLI Tools", "Databases"),
    ]),
    "binary-analysis": (12, [
        ("Hacking/Penetration Testing", "Backdoors/exploits"),
        ("CLI Tools", "System Diagnostics/Debuggers"),
        ("Hacking/Penetration Testing", "Pentesters arsenal tools"),
    ]),
    "payloads-and-wordlists": (12, [
        ("Hacking/Penetration Testing", "Wordlists and Weak passwords"),
        ("Hacking/Penetration Testing", "Backdoors/exploits"),
        ("Web Tools", "Passwords"), ("Web Tools", "CVE/Exploits databases"),
    ]),
    "containers-and-cloud": (12, [
        ("Containers/Orchestration", "CLI Tools"),
        ("Containers/Orchestration", "Security"),
        ("Containers/Orchestration", "Web Tools"),
        ("Systems/Services", "Other Services"),
    ]),
    "practice-labs": (12, [
        ("Hacking/Penetration Testing", "Web Training Apps (local installation)"),
        ("Hacking/Penetration Testing", "Labs (ethical hacking platforms/trainings/CTFs)"),
        ("Hacking/Penetration Testing", "CTF platforms"),
        ("Networks", "Labs"),
    ]),
}

HEADERS = {
    "reconnaissance": ("security-recon", "Reconnaissance",
                       "Map the attack surface before testing anything: subdomain enumeration, DNS, live hosts, and HTTP fingerprinting."),
    "web-application": ("web-security-testing", "Web application testing",
                        "Test a web app or API for injection, XSS, access-control, CORS and authentication flaws."),
    "network-security": ("network-security", "Network and protocol testing",
                         "Assess network exposure and protocol security: ports, services, packet capture, TLS."),
    "host-hardening": ("host-hardening", "Host hardening and audit",
                       "Audit a Linux/Unix host: sudo, permissions, rootkits, packages, audit logging."),
    "binary-analysis": ("binary-analysis", "Binary analysis",
                        "Disassemble, debug, fuzz and triage native code."),
    "payloads-and-wordlists": ("payloads-wordlists", "Payloads and wordlists",
                               "Curated payload lists, wordlists and exploit references."),
    "containers-and-cloud": ("containers-cloud", "Containers and cloud",
                             "Container, orchestration and cloud security."),
    "practice-labs": ("practice-labs", "Practice labs",
                      "Deliberately vulnerable apps, CTFs and training platforms."),
}

WORKFLOW = """## The skill set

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
"""


# A category's entries must mention one of its include words and none of its
# exclude words, so a port scanner cannot drift into web testing and a
# disassembler cannot drift into reconnaissance.
TOPICS = {
    "reconnaissance": (("dns", "subdomain", "recon", "osint", "crawl", "crawler",
                        "domain", "whois", "shodan", "asset", "scan", "enumerat",
                        "certificate", "url", "harvest"), ()),
    "web-application": (("web app", "xss", "sql", "cors", "http", "api", "explicit",
                         "header", "waf", "fuzz", "injection", "browser", "web security",
                         "web app"), ("kernel", "fuzzer", "disassembl", "exploit development")),
    "network-security": (("network", "port", "packet", "tcp", "udp", "dns", "tls",
                          "ssl", "sniff", "capture", "traffic", "protocol", "ssh"), ()),
    "host-hardening": (("host", "hardening", "audit", "rootkit", "sudo", "permission",
                        "log", "selinux", "apparmor", "benchmark", "complianc",
                        "baseline", "vulnerability", "patch", "osquery", "auditd"), ()),
    "binary-analysis": (("disassembl", "debugg", "decompil", "reverse", "binary",
                         "fuzz", "gdb", "ida", "ghidra", "radare", "exploit development",
                         "kernel fuzzer", "fuzzer", "memory"),
                        ("web app", "intercept", "http proxy", "sql injection",
                         "xss", "browser")),
    "payloads-and-wordlists": ((), ()),
    "containers-and-cloud": (("container", "docker", "kubernetes", "k8s", "cloud",
                              "orchestrat", "podman", "image", "registry"), ()),
    "practice-labs": (("training", "lab", "ctf", "vulnerable", "wargame", "practice",
                       "challenge", "playground", "intentionally", "deliberately"), ()),
}


def topical(e, cat):
    include, exclude = TOPICS.get(cat, ((), ()))
    blob = (e["name"] + " " + e["desc"]).lower()
    if exclude and any(x in blob for x in exclude):
        return False
    if include and not any(x in blob for x in include):
        return False
    return True


def table(items):
    rows = ["| Tool | What it is | Link |", "|---|---|---|"]
    for e in items:
        d = (e["desc"] or "").replace("|", "\\|")
        if len(d) > 110:
            d = d[:107] + "..."
        rows.append(f"| {e['name']} | {d} | <{e['url']}> |")
    return "\n".join(rows)


def build(entries):
    os.makedirs(OUT, exist_ok=True)
    total = 0
    for cat, (limit, sources) in CATEGORIES.items():
        pool = [e for e in entries
                if (e["chapter"], e["sub"]) in sources and topical(e, cat)]
        ranked = sorted(pool, key=score, reverse=True)
        # Keep a positive-score cut, up to `limit`.
        kept = [e for e in ranked if score(e) > 0][:limit]
        # Dedup by URL.
        seen, final = set(), []
        for e in kept:
            if e["url"] in seen:
                continue
            seen.add(e["url"])
            final.append(e)
        name, title, blurb = HEADERS[cat]
        body = f"""---
name: {name}
description: {blurb} Use when the task touches {cat.replace('-', ' ')}.
---

{ATTRIB}
# {title}

{blurb}

## Tools

{table(final)}

## Method

1. Name the target and the scope in writing before any action.
2. Start with the least invasive tool that answers the question.
3. Record the exact command and its output for every claim.
4. Escalate only within the authorized scope.

{WORKFLOW}
"""
        d = os.path.join(OUT, cat, name)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write(body)
        total += len(final)
        print(f"  {cat}/{name}: {len(final)} of {len(pool)} entries kept")

    print(f"kept {total} entries across {len(CATEGORIES)} categories")


if __name__ == "__main__":
    build(load())
