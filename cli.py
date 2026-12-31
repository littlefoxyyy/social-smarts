"""Command line interface. All work happens in insights/workflow.py."""

import argparse
import json
import sys
from pathlib import Path

from insights.errors import InsightsError
from insights.login import BROWSERS, read_logins
from insights.models.claude_code import ClaudeCode
from insights.render import record_dict, to_json, to_markdown
from insights.store import Store
from insights.text import problem, t
from insights.window import LoginWindow
from insights.workflow import ask, prepare, prepare_upload

OWNER = "command-line"


def parse(arguments):
    parser = argparse.ArgumentParser(description="Explain one social media post, with evidence for every point.")
    parser.add_argument("link", nargs="?", help="link to one post on TikTok, YouTube, Instagram, X, Facebook or LinkedIn")
    parser.add_argument("-q", "--question", default="", help="what you want to know")
    parser.add_argument("--video", type=Path, help="use this video file instead of a link")
    parser.add_argument("--text", help="use this post text, alone or with --video")
    parser.add_argument("--language", choices=("id", "en"), default="id", help="report language (default: id)")
    parser.add_argument("--json", action="store_true", help="print JSON instead of Markdown")
    parser.add_argument("-o", "--output", type=Path, help="write the report to this file")
    parser.add_argument("--evidence-only", action="store_true", help="show the evidence and stop; no model is called")
    parser.add_argument("--login", choices=("app", *BROWSERS), help="if the post needs it, use the login saved in the app, or the one in this browser")
    parser.add_argument("--refresh", action="store_true", help="get the post again even if it is saved")
    parser.add_argument("--delete-all", action="store_true", help="delete all material saved by this command")
    options = parser.parse_args(arguments)
    if not options.delete_all and bool(options.link) == bool(options.video or options.text):
        parser.error("give either a link, or --video and/or --text")
    return options


def main(arguments=None, model=None, store=None):
    options = parse(arguments)
    language = options.language
    store = store or Store()
    if options.delete_all:
        store.delete_owner(OWNER)
        return 0
    model = model or ClaudeCode()

    def progress(state):
        print(t(state, language, model=model.name) + "…" * (state != "ready"), file=sys.stderr)

    try:
        if options.link:
            record = prepare(options.link, OWNER, store, progress, options.refresh, login=login_reader(options.login))
        else:
            record = prepare_upload(OWNER, store, options.video, options.text, progress)
        if options.evidence_only:
            write(json.dumps(record_dict(record), ensure_ascii=False, indent=2), options.output)
            return 0
        print(t("disclosure", language, n=model.max_images, provider=model.provider, model=model.name), file=sys.stderr)
        result = ask(record, options.question, model, store, language, progress)
        write(to_json(result) if options.json else to_markdown(result), options.output)
    except InsightsError as error:
        print(problem(error, language), file=sys.stderr)
        return 1

    while sys.stdin.isatty() and not options.output and not options.json:
        try:
            question = input(f"\n{t('follow_up', language)}: ").strip()
            if not question:
                break
            print(to_markdown(ask(record, question, model, store, language, progress)))
        except InsightsError as error:
            print(problem(error, language), file=sys.stderr)
        except (EOFError, KeyboardInterrupt):
            break
    return 0


def login_reader(choice):
    if choice == "app":
        return LoginWindow().cookies
    return choice and (lambda platform: read_logins(choice, [platform])[platform])


def write(text, path):
    if path:
        path.write_text(text, encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    sys.exit(main())
