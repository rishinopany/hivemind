"""`hive guide [<topic>]`: print the judgment for one kind of work from `guides/`, or list the topics."""

import os

from . import output
from .common import HiveError, read_or_none

GUIDES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "guides")


def topics():
    """{topic: one-line summary}, from each guide's `> ` line under its title."""
    names = sorted(n[:-3] for n in os.listdir(GUIDES) if n.endswith(".md")) if os.path.isdir(GUIDES) else []
    out = {}
    for n in names:
        lines = read_topic(n).split("\n")
        out[n] = next((l[2:].strip() for l in lines if l.startswith("> ")), "")
    return out


def read_topic(topic):
    text = read_or_none(os.path.join(GUIDES, topic + ".md")) if topic.replace("-", "").isalnum() else None
    if text is None:
        raise HiveError("no guide %r" % topic, output.NOT_FOUND, "hive guide")
    return text


def register(sub):
    p = output.noun(sub, "guide", "Print how to do one kind of work, or list the topics.",
                    ["hive guide", "hive guide spec", "hive guide close --json"], "nothing")
    p.set_defaults(func=main)
    p.add_argument("topic", nargs="?")
    output.flags(p)


def main(a, hive_root):
    if a.topic:
        text = read_topic(a.topic)
        return output.emit({"topic": a.topic, "text": text}, text)
    t = topics()
    width = max(map(len, t), default=0)
    return output.emit([{"topic": k, "summary": v} for k, v in t.items()],
                       "".join("%-*s  %s\n" % (width, k, v) for k, v in t.items()) +
                       "\nRead one with `hive guide <topic>`.\n")
