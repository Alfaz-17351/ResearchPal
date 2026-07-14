"""Per-document tags + lightweight metadata cache (Zotero-like)."""

import os
import json


class TagStore:
    def __init__(self, tags_path: str, meta_path: str):
        self.tags_path = tags_path
        self.meta_path = meta_path
        self.tags = self._load(tags_path)     # {filename: [tag, ...]}
        self.meta = self._load(meta_path)     # {filename: {title, authors, year}}

    @staticmethod
    def _load(path):
        try:
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def _save(self, path, obj):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(obj, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"TagStore save error: {e}")

    # ── tags ──────────────────────────────────────────────────────────────────
    def get_tags(self, name):
        return self.tags.get(name, [])

    def set_tags(self, name, tags):
        self.tags[name] = sorted({t.strip() for t in tags if t.strip()})
        self._save(self.tags_path, self.tags)

    def add_tag(self, name, tag):
        tag = tag.strip()
        if not tag:
            return
        cur = set(self.tags.get(name, []))
        cur.add(tag)
        self.set_tags(name, cur)

    def remove_tag(self, name, tag):
        cur = [t for t in self.tags.get(name, []) if t != tag]
        self.set_tags(name, cur)

    def rename_file(self, old, new):
        if old in self.tags:
            self.tags[new] = self.tags.pop(old)
            self._save(self.tags_path, self.tags)

    def drop(self, name):
        changed = False
        for store, path in ((self.tags, self.tags_path), (self.meta, self.meta_path)):
            if name in store:
                store.pop(name)
                self._save(path, store)
                changed = True
        return changed

    def all_tags_with_counts(self, names=None):
        counts = {}
        for fn, tags in self.tags.items():
            if names is not None and fn not in names:
                continue
            for t in tags:
                counts[t] = counts.get(t, 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].lower())))

    # ── metadata cache ──────────────────────────────────────────────────────────
    def get_meta(self, name):
        return self.meta.get(name, {})

    def set_meta(self, name, data):
        self.meta[name] = data
        self._save(self.meta_path, self.meta)

    def has_meta(self, name):
        return name in self.meta
