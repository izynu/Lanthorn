---
name: web-browsing
description: Read pages, extract data, or drive a real browser. Use when a task needs live web content, many URLs at once, a signed-in session, clicking forms, or JavaScript that only a full browser runs.
---

# Web browsing

Two engines sit behind one command, `zynu-browse`. Choose by what the task needs.

| Need | Engine | Command |
|---|---|---|
| Read one page as text or HTML | Obscura | `zynu-browse read <url>` |
| Read many URLs fast | Obscura (concurrent) | `zynu-browse scrape <url>...` |
| Evaluate JavaScript on a page | Obscura | `zynu-browse read <url> --eval '<expr>'` |
| Click, fill, sign in, follow a flow | Bladebro (real Chromium) | `zynu-browse interact <url>` then `act` / `see` |
| A screenshot | Bladebro | `zynu-browse shot --marks` |

## Why two

- **Obscura** is a Rust engine that runs JavaScript in V8 without starting a Chromium process. It is the fastest, cheapest way to read a page or a list of pages, and it is what you use for reconnaissance and bulk extraction.
- **Bladebro** drives a real Chromium through the DevTools protocol. It holds a live page model with stable element references, and it is the only one of the two that can click, fill, or keep a signed-in session.

If a `read` returns nothing useful because the page builds itself with JavaScript and needs interaction, switch to **Bladebro** for that page. If an `interact` flow is slow and all you needed was the text, switch back to **Obscura**.

## Reading with Obscura

```
zynu-browse read https://example.com
zynu-browse read https://example.com --eval 'document.title'
zynu-browse scrape https://a.example https://b.example --concurrency 10
```

Output is JSON by default from `scrape`, and HTML from `read`. Respect `--obey-robots` on sites where that applies.

## Driving Bladebro

```
zynu-browse interact https://example.com        # open and read
zynu-browse see content                          # page as text
zynu-browse see outline                          # headings
zynu-browse see extract links --json             # structured records
zynu-browse act e5 click                          # click the element labelled e5
zynu-browse shot --marks                          # screenshot with element refs
zynu-browse stop
```

Element references (`e1`, `e2`, ...) come from the last `see` or `interact`. They survive re-renders until the page navigates. After a navigation, take a fresh `see` before acting.

An interactive challenge that cannot be solved returns a `blocked:` verdict. Report it; do not work around it.

## In a larger task

Reconnaissance (`security-recon`) uses Obscura to map hosts and read pages at scale. Web testing (`web-security-testing`) uses Bladebro when a flow needs authentication or interaction, and Obscura when it does not. Payload and wordlist work (`payloads-wordlists`) is plain files, no browser.

## Setup

```
zynu-claude browse --help          # show the routes
zynu-browse which                  # which engines are installed and their versions
```

Obscura is bundled by the installer. Bladebro installs with `npm install -g bladebro`, or set `ZYNU_BLADEBRO_BIN` to a prebuilt binary.
