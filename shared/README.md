# shared

- `farben/farben.json` – alle Farbkombinationen der Einstellung „Darstellung“ (Karte e18e7a37), gelesen von Android und Ubuntu.
  Die Liste „paletten“ stammt aus dem GNOME-Terminal [Ptyxis](https://gitlab.gnome.org/chergert/ptyxis)
  (GPL-3.0-or-later) und ist für Sprechblasen umgerechnet.
- `umfragen/faelle.json` – Testfälle für Umfragen (f076, Karte 804a35ed): was gültig ist und wie Stimmen gezählt werden, gelesen von
  den Tests für Android und Ubuntu.
- `anrufe/faelle.json` – Testfälle für Sprachanrufe (Karte 1ce3a760): wann es klingelt, wer antwortet und was im Verlauf steht, gelesen von
  den Tests für Android und Ubuntu.
- `ausschnitt/faelle.json` – Testfälle für den Ausschnitt eines Profilbilds (Karte afaa478e): verschieben, vergrößern und welches Quadrat
  des Fotos übrig bleibt, gelesen von den Tests für Android und Ubuntu.
- `verschwinden/faelle.json` – Testfälle für verschwindende Nachrichten (f145): ab wann die Zeit läuft, was danach bleibt und was mit Zitaten
  geschieht, gelesen von den Tests für Android und Ubuntu.
- `schriften/` – die sechs Schriften für Texte auf Fotos und Videos (Karte 4785b820), alle unter der SIL Open Font License, die Lizenz liegt
  jeweils daneben. Bis auf Lora sind sie auf lateinische Zeichen gekürzt (`tools/schriften.py`). Lora bleibt unverändert, weil der Name
  sonst nicht erlaubt wäre.
- `texte/faelle.json` – Testfälle für Texte auf Fotos und Videos (Karte 4785b820): Schriften, Flächen und Schriftfarbe, gelesen von den
  Tests für Android und Ubuntu.

Sonst siehe ../README.md (Abschnitt „Aufbau“) und ../docs/ARCHITEKTUR.md.
