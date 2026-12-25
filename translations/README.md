# Translate OpenThinRDP: one file per language

Each file here holds **every text of OpenThinRDP in one language**, each once: the screens of the thin clients, the
windows of the [manager](https://github.com/OpenThinRdp/openthinrdp-manager) and of OpenThinRDP Assistant. Every
program gets the same file and takes the texts it needs. One file to translate, one file to send.

| File | Language |
|---|---|
| [en.txt](en.txt) | English, the base of all of them |
| [de.txt](de.txt) | Deutsch |
| [es.txt](es.txt) | Español |
| [fr.txt](fr.txt) | Français |
| [it.txt](it.txt) | Italiano |
| [nl.txt](nl.txt) | Nederlands |
| [zh.txt](zh.txt) | 简体中文 |

## A new language, or a better one

1. Download the file of your language, or [en.txt](en.txt) for a new one and rename it with the two letters of the
   language (`pt.txt`, `pl.txt`...).
2. Translate what comes after `=`. Keep `{0}`, `{1}`, `%s`, `%d`, `\n` and `<b>` `<small>` `<code>` as they are.
   Setting keys (`BROKER`...), values (`on`, `off`...), file names and product names stay as they are. A text on
   more lines goes on with lines that start with `|`.
3. Do as much as you like: a line left in English stays English. The texts at the top, whose key is all capitals (as
   `SIGNIN`), already give your language to the thin clients; the manager offers a language once at least half of the
   file is translated.
4. Send it: open a [Translation issue](https://github.com/OpenThinRdp/openthinrdp/issues/new?template=translation.yml)
   and drag the `.txt` into it, or open a pull request with the changed file.

Try it before sending: in the manager, *Settings > Manager > Add a language...* takes the `.txt` as it is. The devices
get it at their next report, and the manager offers it in its language list once half of the file is translated, both
marked *not signed*.

The files are read as text, never run, and checked before use:
[the rules](../docs/configuration.md#languages). Thank you!

## Glossary: one word for one thing

The same thing has the same name in every text of a language. Keep to these words, and to one form of address.
A screen name quoted in a text (a button, a page, a choice, each step of `Page > Tab`) is written exactly as that
language shows it; what is typed or looked up (names of settings, their values, paths, file names, addresses) stays
as in English. `tests/python/test_literals.py` checks both.

| English | Deutsch | Español | Français | Italiano | Nederlands | 简体中文 |
|---|---|---|---|---|---|---|
| (to the person) | Sie | tú | vous | tu | u | 你 |
| device (the thin client that runs OpenThinRDP) | Gerät | dispositivo | appareil | postazione | apparaat | 设备 |
| computer (the one a session opens) | Computer | equipo | ordinateur | computer | computer | 电脑 |
| management folder | Verwaltungsordner | carpeta de administración | dossier de gestion | cartella di gestione | beheermap | 管理文件夹 |
| manager (the program) | Manager | gestor | gestionnaire | gestore | manager | 管理器 |
| broker | Broker | broker | broker | broker | broker | 代理 |
| USB stick | USB-Stick | memoria USB | clé USB | chiavetta | USB-stick | U 盘 |

- **Deutsch**: *Sie* also in the messages to the user of a device; no *du*, also in the imperatives (*Klicken Sie*).
- **Español**: *tú* and its imperatives (*abre*, *elige*, *pulsa*, not *presiona*). *Equipo* is never the device.
- **Français**: *vous*. *Client léger* only where English says *thin client*.
- **Italiano**: *tu*. A device that is not the thin client (USB, Bluetooth, a NAS in the network) is a *dispositivo*.
- **Nederlands**: *u*. *Beheerder* is a person (the administrator), never the program. The screen is the *bureaublad*.
- **中文**: *你*. The product names of Microsoft keep theirs (*RD 连接代理*).
