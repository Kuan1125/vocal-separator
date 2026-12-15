# -*- coding: utf-8 -*-
"""UI language for the Audio Separator (繁體中文 / English).

Strings live in i18n\\<lang>.json. The chosen language is saved in settings.json;
with no setting yet, it follows the Windows display language (Chinese -> zh-TW,
English -> en, anything else -> zh-TW).
Kept free of heavy imports.
"""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
I18N_DIR = os.path.join(HERE, "i18n")
SETTINGS = os.path.join(HERE, "settings.json")
LANGS = ["zh-TW", "en"]
DEFAULT = "zh-TW"

_STRINGS = {}
_lang = None
_hooks = []  # callables(lang) run after a switch, e.g. the desktop window title


def _load(lang):
    if lang not in _STRINGS:
        with open(os.path.join(I18N_DIR, lang + ".json"), encoding="utf-8-sig") as f:
            _STRINGS[lang] = json.load(f)
    return _STRINGS[lang]


def _windows_lang():
    try:
        import ctypes

        lid = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF  # primary language id
        return {0x04: "zh-TW", 0x09: "en"}.get(lid, DEFAULT)
    except Exception:
        return DEFAULT


def _read_settings():
    try:
        with open(SETTINGS, encoding="utf-8-sig") as f:  # tolerate a BOM (Notepad, PowerShell)
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def get_setting(key, default=None):
    """Other saved preferences (e.g. the colour theme) share settings.json with the language."""
    return _read_settings().get(key, default)


def set_setting(key, value):
    d = _read_settings()
    d[key] = value
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except OSError:
        pass


def get_lang():
    global _lang
    if _lang is None:
        v = _read_settings().get("language")
        _lang = v if v in LANGS else _windows_lang()
    return _lang


def set_lang(lang):
    global _lang
    if lang not in LANGS:
        lang = DEFAULT
    _lang = lang
    d = _read_settings()
    d["language"] = lang
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except OSError:
        pass
    for h in list(_hooks):
        try:
            h(lang)
        except Exception:
            pass
    return lang


def on_change(fn):
    _hooks.append(fn)


def t(key, lang=None, **kw):
    """Text for key in the current (or given) language; falls back to zh-TW, then to the key."""
    s = _load(lang or get_lang()).get(key)
    if s is None:
        s = _load(DEFAULT).get(key, key)
    return s.format(**kw) if kw else s


def all_langs(key):
    return [t(key, lang=l) for l in LANGS]
