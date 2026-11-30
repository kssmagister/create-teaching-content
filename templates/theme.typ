// theme.typ -- Layout & Stil fuer Unterrichtseinheiten (Reader-Modell v2).
// Dramaturgie: Cover -> Ueberblick (Lernziele + Inhalt) -> [Lehrerteil]
//   -> Vorwissen -> Einleitung -> Haupttext (Text/Quelle/Abbildung/Tabelle)
//   -> Verstaendnisfragen -> Aufgaben -> Glossar -> [Loesungen] -> Apparat.

// Pakete liegen gebuendelt in assets/typst-packages (build.py setzt
// --package-cache-path), es wird nichts heruntergeladen.
#import "@preview/fletcher:0.6.0" as fletcher: diagram, node, edge

// ---- Schriften ---------------------------------------------------------
// Eine Serifenfamilie fuer Fliesstext und Ueberschriften (Spectral, statische
// Schnitte Regular..Bold), Libre Franklin fuer Labels, Kopfzeile, Tabellenkopf.
#let body-font = ("Spectral", "New Computer Modern")
#let display-font = body-font
#let sans-font = ("Libre Franklin", "DejaVu Sans")

// ---- Farbpalette (ruhig, blau/grau) -----------------------------------
#let ink = rgb("#1f2933")
#let muted = rgb("#5b6b7a")
#let accent = rgb("#2c5282")
#let accent-soft = rgb("#eef3f8")
#let teach = rgb("#2f6b5f")       // Lernziele, Verstaendnisfragen (Salbeigruen)
#let teach-soft = rgb("#eef4f1")
#let warn = rgb("#9a3412")
#let warn-soft = rgb("#fff4ed")
#let line-grey = rgb("#d5dbe1")

// ---- Satzspiegel -------------------------------------------------------
// 15 cm Satzbreite bei 11 pt Spectral ~ 70-75 Zeichen pro Zeile.
#let textbreite = 15cm

// ---- Dokument-Setup ----------------------------------------------------
#let conf(titel: "", variant: "teacher", doc) = {
  set document(title: titel)
  set page(
    paper: "a4",
    margin: (top: 2.4cm, bottom: 2.4cm, x: (21cm - textbreite) / 2),
    header: context {
      if counter(page).get().first() > 1 {
        set text(font: sans-font, size: 8.5pt, fill: muted)
        grid(
          columns: (1fr, auto),
          align(left)[#titel],
          align(right)[#if variant == "student" [Schülerversion] else [Lehrerversion]],
        )
        line(length: 100%, stroke: 0.4pt + line-grey)
      }
    },
    footer: context {
      if counter(page).get().first() > 1 {
        set text(font: sans-font, size: 8.5pt, fill: muted)
        align(center)[#counter(page).display()]
      }
    },
  )
  // Fliesstext mit Mediaevalziffern (onum) -- ruhiger Lesefluss.
  set text(font: body-font, size: 11pt, fill: ink, lang: "de",
           hyphenate: true, number-type: "old-style")
  set par(justify: true, leading: 0.75em, spacing: 1.15em)

  // Abbildungen und Tabellen: eigene Zaehler, deutsche Kuerzel.
  set figure(numbering: "1")
  show figure.where(kind: image): set figure(supplement: [Abb.])
  show figure.where(kind: table): set figure(supplement: [Tab.])
  show figure.caption: set text(size: 9pt, fill: muted, font: sans-font)
  set figure.caption(separator: [ — ])

  // Nummerierung ueber drei Ebenen (1 / 1.1 / 1.1.1), Ebene 4 unnummeriert.
  // Unterhalb unnummerierter Abschnitte (z. B. Lehrerhinweise) steht die
  // Rubrik-Nummer auf 0 -> dort keine Nummer statt "0.1".
  set heading(numbering: (..n) => {
    let n = n.pos()
    if n.len() <= 3 and n.first() > 0 { n.map(str).join(".") }
  })
  show heading: set text(font: display-font, fill: ink)
  // Hierarchie (PDF/UA-1: erste Ueberschrift Ebene 1, keine Ebene ueberspringen):
  //   1 = Rubrik (nummeriert) bzw. Abschnitt (unnummeriert, siehe unten)
  //   2 = Zwischentitel im Text (Markdown-Ueberschriften, von markup.py normalisiert)
  //   3/4 = Unterebenen
  let nummer(it) = if it.numbering != none and counter(heading).get().first() > 0 {
    text(font: sans-font, weight: "bold", fill: accent, number-type: "lining", counter(heading).display(it.numbering))
    h(0.55em)
  }
  show heading.where(level: 2): it => context block(above: 1.5em, below: 0.6em, sticky: true,
    text(size: 13pt, weight: "semibold")[#nummer(it)#it.body])
  show heading.where(level: 3): it => context block(above: 1.25em, below: 0.5em, sticky: true,
    text(size: 11.5pt, weight: "semibold")[#nummer(it)#it.body])
  show heading.where(level: 4): it => block(above: 1.0em, below: 0.45em, sticky: true,
    text(size: 11pt, style: "italic", fill: muted, it.body))
  // Rubrik: Farbflaeche mit Nummer, kein erzwungener Seitenumbruch
  // (jede Rubrik beginnt ueber rubrik() auf einer neuen Seite).
  show heading.where(level: 1): it => block(
    width: 100%, above: 1.8em, below: 1.0em, breakable: false, sticky: true,
    fill: accent-soft, radius: 3pt, inset: (x: 0.8em, y: 0.65em),
    grid(
      columns: (auto, 1fr), column-gutter: 0.7em, align: horizon,
      text(font: sans-font, size: 17pt, weight: "bold", fill: accent, number-type: "lining")[#counter(heading).display(it.numbering)],
      text(font: display-font, size: 17pt, weight: "semibold", fill: ink)[#it.body],
    ),
  )
  // Unnummerierte Abschnitte (Inhalt, Lehrerhinweise, Bibliografie, Verzeichnisse):
  // semantisch Ebene 1, optisch schlicht. Muss NACH der Rubrik-Regel stehen
  // (die zuletzt definierte Show-Regel greift zuerst).
  show heading.where(level: 1, outlined: false): it => block(above: 1.5em, below: 0.7em, sticky: true,
    text(size: 14pt, weight: "semibold", it.body))

  // Verzeichnisse (Inhalt, Abbildungen, Tabellen) einheitlich serifenlos.
  show outline.entry: set text(font: sans-font, size: 10pt, number-type: "lining")
  set list(indent: 0.6em, spacing: 0.7em)
  set enum(indent: 0.6em, spacing: 0.7em)
  show quote.where(block: true): it => block(
    inset: (left: 1em, y: 0.2em),
    stroke: (left: 2pt + line-grey),
    text(style: "italic", fill: muted, it.body),
  )
  doc
}

// ---- Callout-Boxen -----------------------------------------------------
// Schlichter Hinweis: Farbflaeche mit Randbalken, optional Versal-Titel.
#let callout(title: none, fill: accent-soft, bar: accent, body) = {
  block(
    width: 100%, fill: fill, inset: (x: 1em, y: 0.9em), radius: 2pt,
    stroke: (left: 3pt + bar), breakable: true,
    {
      if title != none {
        text(font: sans-font, weight: "bold", size: 9.5pt, fill: bar, tracking: 0.4pt)[#upper(title)]
        v(0.4em, weak: true)
      }
      body
    },
  )
}
// Kasten mit Kopfleiste (Lernziele, Aufgaben): Titel in getoenter Leiste,
// Inhalt auf Weiss, duenner Rahmen in der Akzentfarbe.
#let kopfbox(titel, farbe: accent, fill: accent-soft, body) = block(
  width: 100%, breakable: true, radius: 3pt, clip: true,
  stroke: 0.7pt + farbe.lighten(35%), above: 1.1em, below: 1.1em,
  {
    block(width: 100%, fill: fill, inset: (x: 0.9em, y: 0.45em), below: 0pt, sticky: true,
      text(font: sans-font, size: 9.5pt, weight: "bold", fill: farbe, number-type: "lining")[#titel])
    block(width: 100%, inset: (x: 0.9em, top: 0.6em, bottom: 0.75em), above: 0pt, body)
  },
)
#let objectives-box(title: "Lernziele", body) = kopfbox(title, farbe: teach, fill: teach-soft, body)
#let questions-box(body) = callout(fill: teach-soft, bar: teach, body)
#let teacher-box(title: "Für die Lehrkraft", body) = callout(title: title, fill: accent-soft, bar: accent, body)
#let warn-box(title: "Prüfen vor Gebrauch", body) = callout(title: title, fill: warn-soft, bar: warn, body)
#let prior-box(title: "Vorwissen aktivieren", body) = callout(title: title, fill: accent-soft, bar: accent, body)

// ---- Cover -------------------------------------------------------------
// Mit 'bild': vollflaechiges Titelbild, Textzeilen oben links, Autor/Klasse/
// E-Mail in einer Box unten rechts. Ohne 'bild': einfaches zentriertes
// Textlayout (Fallback, falls keine Titelseite gestaltet wurde).
#let cover(titel: "", fach: "", stufe: "", dauer: "", zeilen: (), variant: "teacher", bild: none,
           kicker: "", autor: "", klasse: "", email: "") = {
  if bild != none {
    set page(header: none, footer: none, margin: 0pt,
      background: image(bild, width: 100%, height: 100%, fit: "cover"))
    // Titelbereich als halbtransparente Tafel (wie die Box unten rechts),
    // damit er auf hellen wie dunklen Bildern lesbar bleibt. Die Tafel
    // schrumpft auf die Textbreite, maximal 80 % der Seitenbreite.
    if kicker != "" or zeilen.len() > 0 {
      place(top + left, dx: 1.6cm, dy: 1.6cm, block(width: 80%, box(
        fill: white.transparentize(15%), inset: (x: 16pt, y: 14pt), radius: 3pt,
        stroke: (left: 3pt + accent),
        {
          set par(justify: false, leading: 9pt)
          set text(font: sans-font, hyphenate: false)
          if kicker != "" {
            block(above: 0pt, below: 12pt,
              text(size: 10.5pt, weight: "bold", fill: accent, tracking: 1.6pt)[#upper(kicker)])
          }
          // Abstand in pt, nicht em: em bezoege sich hier auf 11 pt.
          for l in zeilen {
            block(above: 0pt, below: 13pt, text(size: 28pt, weight: "bold", fill: ink)[#l])
          }
        },
      )))
    }
    if autor != "" or klasse != "" or email != "" {
      place(bottom + right, dx: -1.6cm, dy: -1.6cm, block(
        fill: white.transparentize(15%), inset: (x: 1em, y: 0.8em), radius: 3pt,
        align(right, {
          if autor != "" { text(font: sans-font, size: 10.5pt, weight: "bold", fill: ink)[#autor]; linebreak() }
          if klasse != "" { text(font: sans-font, size: 9.5pt, fill: ink)[#klasse]; linebreak() }
          if email != "" { text(font: sans-font, size: 9.5pt, fill: muted)[#email] }
        }),
      ))
    }
  } else {
    set page(header: none, footer: none)
    v(2.3cm)
    align(center)[
      #text(font: sans-font, size: 10pt, fill: accent, tracking: 2pt)[UNTERRICHTSEINHEIT]
      #v(0.7cm)
      #text(font: display-font, size: 30pt, weight: "semibold", fill: ink)[#titel]
      #v(0.5cm)
      #text(font: sans-font, size: 11pt, fill: muted)[
        #fach #if stufe != "" [ · #stufe ] #if dauer != "" [ · #dauer ]
      ]
    ]
    v(1.3cm); align(center, line(length: 28%, stroke: 0.6pt + line-grey)); v(1.3cm)
    if zeilen.len() > 0 {
      align(center)[
        #for l in zeilen {
          text(font: display-font, size: 13pt, style: "italic", fill: accent)[#l]
          v(0.5cm, weak: true)
        }
      ]
    }
    align(center + bottom)[
      #v(1fr)
      #text(font: sans-font, size: 9pt, fill: muted)[
        #if variant == "student" [Schülerversion] else [Lehrerversion] · erstellt mit create-teaching-content
      ]
    ]
  }
  pagebreak()
}

// ---- Unnummerierter Abschnitt (Ebene 1, nicht im Inhaltsverzeichnis) ---
#let abschnitt(titel) = heading(level: 1, outlined: false, numbering: none, titel)

// ---- Ueberblick: Lernziele + Inhaltsverzeichnis ------------------------
// objectives-body: none = ohne Lernziele; inhalt: false = ohne Inhaltsverzeichnis
// (Teile-Auswahl, build.py --ohne).
// schueler: Lernziele fuer Schueler (einfache Sprache), gleiches Kastenlayout.
#let overview(objectives-body, schueler: none, inhalt: true) = {
  pagebreak(weak: true)
  if objectives-body != none {
    objectives-box(objectives-body)
    v(1em)
  }
  if schueler != none {
    objectives-box(title: "Lernziele für Schüler", schueler)
    v(1em)
  }
  if inhalt {
    // Inhaltsverzeichnis bis Ebene 3; Rubriken fett mit etwas Abstand davor.
    set outline(indent: auto)
    show outline.entry.where(level: 1): set text(size: 10.5pt, weight: "bold")
    show outline.entry.where(level: 1): set block(above: 0.9em)
    // Titel + Verzeichnis als ein Block: 'sticky' greift bei outline nicht,
    // sonst kann "Inhalt" allein unten auf der Seite stehen bleiben.
    block(breakable: false, { abschnitt[Inhalt]; outline(title: none, target: heading, depth: 3) })
  }
  pagebreak(weak: true)
}

// ---- Rubrik-Trenner ----------------------------------------------------
// Jede Rubrik beginnt auf einer neuen Seite, damit kein Titel allein unten
// auf einer Seite stehen bleibt.
#let rubrik(titel) = {
  pagebreak(weak: true)
  heading(level: 1, titel)
}

// ---- Quellentext (eingerueckt, kursiv, kleiner) ------------------------
#let quelle(autor: none, titel: none, body) = block(
  width: 100%, inset: (left: 1em, y: 0.3em), stroke: (left: 2pt + accent), breakable: true,
  {
    set text(size: 9.5pt)
    set par(leading: 0.65em)
    emph(body)
    if autor != none or titel != none {
      v(0.4em, weak: true)
      set text(size: 8.5pt, fill: muted, font: sans-font)
      align(right)[— #if autor != none [#autor]#if titel != none [, #emph(titel)]]
    }
  },
)

// ---- Abbildung ---------------------------------------------------------
// 'alt' = Alternativtext fuer Screenreader (PDF/UA-1 verlangt ihn).
#let abbildung(pfad, beschriftung: "", alt: none, quelle: none, breite: 85%) = figure(
  image(pfad, width: breite, alt: alt),
  caption: {
    beschriftung
    if quelle != none [ #text(size: 8pt)[(Quelle: #quelle)] ]
  },
)

// ---- Tabelle (Versalziffern fuer Spaltenbuendigkeit) -------------------
#let tabelle(kopf: (), zeilen: (), beschriftung: none) = {
  set text(number-type: "lining")
  let head = kopf.map(h => table.cell(fill: accent-soft,
    text(font: sans-font, weight: "bold", size: 9.5pt)[#h]))
  let body-rows = zeilen.map(r => r.map(c => [#c])).flatten()
  let t = table(
    columns: kopf.len(),
    stroke: (x, y) => (bottom: 0.5pt + line-grey),
    inset: (x: 0.7em, y: 0.5em),
    align: left,
    table.header(..head), ..body-rows,
  )
  if beschriftung != none { figure(t, kind: table, caption: beschriftung) } else { t }
}

// ---- Zeitleiste (vertikal, seitenumbruchfaehig) ------------------------
// eintraege: Array von (datum: str, ereignis: content, beleg: str|none, warn: bool).
// 'beleg' wird nur uebergeben, wenn er gedruckt werden soll (Lehrerversion);
// 'warn' markiert Belege, die agent.py in sources/ nicht gefunden hat.
#let zeitleiste(eintraege, beschriftung: none) = {
  let punkt = 3.2pt
  let einzug = 1em
  let zellen = eintraege.map(e => (
    grid.cell(inset: (right: 0.9em, y: 0.45em), align(right,
      text(font: sans-font, size: 9.5pt, weight: "bold", fill: accent, number-type: "lining")[#e.datum])),
    grid.cell(stroke: (left: 1.2pt + line-grey), inset: (left: einzug, y: 0.45em), {
      place(left + top, dx: -einzug - punkt, dy: 0.3em,
        circle(radius: punkt, fill: accent, stroke: 1pt + white))
      e.ereignis
      if e.at("beleg", default: none) != none {
        block(above: 0.35em, text(size: 8pt, fill: if e.warn { warn } else { muted }, font: sans-font)[
          #if e.warn [⚠ Beleg nicht in den Quellen gefunden: ] else [Beleg: ]„#e.beleg“])
      }
    }),
  )).flatten()
  // Volle Breite + linksbuendig (figure zentriert sonst den Inhalt).
  let g = block(width: 100%, align(left, grid(columns: (auto, 1fr), ..zellen)))
  if beschriftung != none {
    show figure.where(kind: "zeitleiste"): set block(breakable: true)
    figure(g, kind: "zeitleiste", supplement: [Zeitleiste], caption: beschriftung)
  } else {
    block(above: 1em, below: 1em, g)
  }
}

// ---- Schaubild (Knoten + Pfeile, fletcher) ----------------------------
// knoten: Array von (id, text: content, zeile, spalte, stil: "standard"|"betont"|"neutral")
// kanten: Array von (von, nach, text: content|none, marks: str, biegung: int)
//   marks im fletcher-Format: "->", "<->", "-", gestrichelt "-->", "<-->", "--".
// 'alt' (Pflicht fuer PDF/UA) erzeugt build.py aus der Struktur.
#let schaubild(knoten, kanten, alt: "", beschriftung: none) = {
  let spalten = calc.max(..knoten.map(k => k.spalte)) + 1
  let max-breite = calc.min(textbreite / spalten - 1.4cm, 5.5cm)  // Spaltenbreite minus Abstand
  let stile = (
    standard: (fill: accent-soft, stroke: 0.8pt + accent, farbe: ink),
    betont: (fill: accent, stroke: 0.8pt + accent, farbe: white),
    neutral: (fill: white, stroke: 0.8pt + line-grey, farbe: ink),
  )
  let pos = (:)
  for k in knoten { pos.insert(k.id, (k.spalte, k.zeile)) }
  let d = diagram(
    spacing: (3.4em, 3.6em),
    node-corner-radius: 3pt,
    node-inset: 0.6em,
    edge-stroke: 0.9pt + muted,
    ..knoten.map(k => {
      let st = stile.at(k.stil, default: stile.standard)
      node((k.spalte, k.zeile), name: label(k.id), fill: st.fill, stroke: st.stroke,
        context {
          // Kein Blocksatz/keine Silbentrennung in Kaesten: nur an Wortgrenzen umbrechen.
          set par(justify: false)
          let inhalt = text(font: sans-font, size: 9.5pt, fill: st.farbe, hyphenate: false, k.text)
          if measure(inhalt).width > max-breite {
            block(width: max-breite, align(center, inhalt))
          } else { inhalt }
        })
    }),
    ..kanten.map(e => {
      let args = (label(e.von), label(e.nach), e.marks)
      let opts = (bend: e.biegung * 1deg, label-sep: 0.3em)
      if e.text != none {
        opts.insert("label", text(font: sans-font, size: 8.5pt, fill: muted, e.text))
        opts.insert("label-fill", white)
      }
      edge(..args, ..opts)
    }),
  )
  let inhalt = block(width: 100%, align(center, d))
  if beschriftung != none {
    figure(inhalt, kind: "schaubild", supplement: [Schaubild], caption: beschriftung, alt: alt)
  } else {
    figure(inhalt, kind: "schaubild", supplement: [Schaubild], numbering: none, alt: alt)
  }
}

// ---- Aufgabe (Kopfleiste "Aufgabe n · AFB II") -------------------------
#let afb-roman(n) = ("I", "II", "III").at(calc.clamp(n, 1, 3) - 1)
#let aufgabe(nummer, afb, body) = kopfbox(
  [Aufgabe #nummer #h(0.35em)·#h(0.35em) AFB #afb-roman(afb)],
  farbe: accent, fill: accent-soft,
  { set text(font: sans-font, size: 10.5pt); body },
)

// ---- Glossar -----------------------------------------------------------
#let glossar(eintraege) = {
  for e in eintraege {
    block(above: 0.6em, below: 0.6em, breakable: false,
      grid(columns: (4.5cm, 1fr), column-gutter: 0.6em,
        text(font: sans-font, weight: "bold", size: 10pt, fill: accent)[#e.begriff],
        [#e.definition]))
  }
}

// ---- Bibliografie ------------------------------------------------------
#let bibliografie(eintraege) = {
  set par(hanging-indent: 1.2em, justify: false)
  set text(size: 10pt)
  for e in eintraege {
    block(below: 0.6em, {
      if "autor" in e [#e.autor: ]
      emph(e.titel)
      if "ort" in e or "verlag" in e or "jahr" in e [. ]
      if "ort" in e [#e.ort#if "verlag" in e [: ] else [, ]]
      if "verlag" in e [#e.verlag, ]
      if "jahr" in e [#str(e.jahr)]
      [.]
      if "url" in e [ #text(size: 8.5pt, fill: muted)[#link(e.url)]]
    })
  }
}

// ---- Verzeichnisse -----------------------------------------------------
#let bildverzeichnis() = context {
  if query(figure.where(kind: image)).len() > 0 {
    block(above: 1.5em, breakable: false, { abschnitt("Bildverzeichnis"); outline(title: none, target: figure.where(kind: image)) })
  }
}
#let tabellenverzeichnis() = context {
  if query(figure.where(kind: table)).len() > 0 {
    block(above: 1.5em, breakable: false, { abschnitt("Tabellenverzeichnis"); outline(title: none, target: figure.where(kind: table)) })
  }
}
