# Translate OpenThinRDP: one file per language

Each file here holds **every text of OpenThinRDP in one language**: the screens of the thin clients and the windows
of the [manager](https://github.com/OpenThinRdp/openthinrdp-manager). One file to translate, one file to send.

| File | Language |
|---|---|
| [en.txt](en.txt) | English, the base of all of them |
| [de.txt](de.txt) | Deutsch |
| [es.txt](es.txt) | Español |
| [fr.txt](fr.txt) | Français |
| [it.txt](it.txt) | Italiano |
| [nl.txt](nl.txt) | Nederlands (the devices; the manager part waits for its translator) |
| [zh.txt](zh.txt) | 简体中文 |

## A new language, or a better one

1. Download the file of your language, or [en.txt](en.txt) for a new one and rename it with the two letters of the
   language (`pt.txt`, `pl.txt`...).
2. Translate what comes after `=`. Keep `{0}`, `{1}`, `%s`, `%d`, `\n` and `<b>` `<small>` `<code>` as they are.
   Setting keys (`BROKER`...), values (`on`, `off`...), file names and product names stay as they are. In
   `[manager]` a text on more lines goes on with lines that start with `|`.
3. Do as much as you like: a line left in English stays English. `[devices]` alone (448 short texts) already gives
   your language to the thin clients.
4. Send it: open a [Translation issue](https://github.com/OpenThinRdp/openthinrdp/issues/new?template=translation.yml)
   and drag the `.txt` into it, or open a pull request with the changed file.

Try it before sending: in the manager, *Settings > The site > Add a language* takes the `.txt` as it is. The devices
get their part at their next report and the manager offers its part in its language list, both marked *not signed*.

The files are read as text, never run, and checked before use:
[the rules](../docs/configuration.md#languages). Thank you!
