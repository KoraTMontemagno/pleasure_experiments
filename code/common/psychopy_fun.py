import math
import re

from psychopy import core, event, visual

from .display import Display, as_display  # noqa: F401 (re-exported)

fontsize = 60
font_type = "DejaVu Sans"
_BACKGROUND_COLOR = (90, 31, 35)
TEXT_COLOR = (226, 216, 206)
VAS_MARKER_COLOR = "darkred"  # VAS marker (pleasure / excitement) before confirming
RESPONSE_LABEL_X = 450  # horizontal distance of the ← No / Yes → labels


class KeyCap:
    """A key drawn as a letter/arrow inside a square, e.g. [E] or [←]."""

    def __init__(self, win, key, height, color, colorSpace="rgb255", font=None):
        self.size = height * 1.35
        self.box = visual.Rect(win, width=self.size, height=self.size, units="pix",
                               lineWidth=3, fillColor=None, lineColor=color,
                               colorSpace=colorSpace)
        self.text = visual.TextStim(win, text=key, height=height * 0.85, units="pix",
                                    color=color, colorSpace=colorSpace, font=font)
        self.pos = (0, 0)

    @property
    def pos(self):
        return self._pos

    @pos.setter
    def pos(self, value):
        self._pos = tuple(value)
        self.box.pos = self._pos
        self.text.pos = self._pos

    def set_color(self, color):
        self.box.lineColor = color
        self.text.color = color

    def draw(self):
        self.box.draw()
        self.text.draw()


class KeyLabel:
    """Answer option: key cap on top, word(s) below - e.g. [←] / No.

    Same interface as the TextStim it replaces: .text ("←\nNo"), .pos,
    .color and .draw(), so code that recolours the chosen answer still works.
    """

    def __init__(self, win, text, pos, height, color, colorSpace="rgb255",
                 font=None, wrapWidth=None):
        self.height = height
        self.cap = KeyCap(win, "", height, color, colorSpace, font)
        self.word = visual.TextStim(win, text="", height=height, units="pix",
                                    color=color, colorSpace=colorSpace, font=font,
                                    wrapWidth=wrapWidth, anchorVert="top")
        self._text = ""
        self.text = text
        self.pos = pos
        self._color = color

    @property
    def text(self):
        return self._text

    @text.setter
    def text(self, value):
        self._text = value
        key, _, word = str(value).partition("\n")
        self.cap.text.text = key
        self.word.text = word

    @property
    def pos(self):
        return self._pos

    @pos.setter
    def pos(self, value):
        x, y = value
        self._pos = (x, y)
        self.cap.pos = (x, y + 0.75 * self.height)
        self.word.pos = (x, y - 0.1 * self.height)

    @property
    def color(self):
        return self._color

    @color.setter
    def color(self, value):
        self._color = value
        self.cap.set_color(value)
        self.word.color = value

    def draw(self):
        self.cap.draw()
        self.word.draw()


class KeyRow:
    """Boxed keys side by side, each with a caption below - e.g. the VAS
    controls [←] move left  [→] move right  [↑] confirm."""

    def __init__(self, win, items, y, height, color, colorSpace="rgb255",
                 font=None, spacing=None):
        spacing = spacing or height * 11
        start = -spacing * (len(items) - 1) / 2
        self.labels = [
            KeyLabel(win, f"{key}\n{caption}", (start + i * spacing, y), height,
                     color, colorSpace, font)
            for i, (key, caption) in enumerate(items)
        ]

    def draw(self):
        for label in self.labels:
            label.draw()


class KeyHint:
    """One reminder line with a boxed key, in a corner of the screen,
    e.g. "Press [E] to stop" (top left) or "Press [O] to report an orgasm"
    (top right), or the intro's "[←] back" / "next [→]" (bottom corners).
    The key is `key` if given, else the first single capital letter."""

    def __init__(self, win, line, side, height, color, colorSpace="rgb255",
                 font=None, margin=20, key=None, vertical="top"):
        if key is not None:
            start = line.index(key)
            prefix, suffix = line[:start].strip(), line[start + len(key):].strip()
        else:
            match = re.search(r"\b([A-Z])\b", line)
            if not match:
                raise ValueError(f"No key letter in reminder line: {line!r}")
            prefix, key, suffix = (line[:match.start()].strip(), match.group(1),
                                   line[match.end():].strip())
        kwargs = dict(height=height, units="pix", color=color,
                      colorSpace=colorSpace, font=font, anchorHoriz="left",
                      alignText="left", wrapWidth=win.size[0])
        self.prefix = visual.TextStim(win, text=prefix, **kwargs) if prefix else None
        self.suffix = visual.TextStim(win, text=suffix, **kwargs) if suffix else None
        self.cap = KeyCap(win, key, height, color, colorSpace, font)
        self.key = key
        gap = height * 0.35
        widths = [part.boundingBox[0] if part else 0
                  for part in (self.prefix, self.suffix)]
        total = widths[0] + self.cap.size + widths[1] + gap * (bool(prefix) + bool(suffix))
        half_w, half_h = win.size[0] / 2, win.size[1] / 2
        x = -half_w + margin if side == "left" else half_w - margin - total
        y = half_h - margin - self.cap.size / 2
        if vertical == "bottom":
            y = -y
        self.y = y
        if self.prefix:
            self.prefix.pos = (x, y)
            x += widths[0] + gap
        self.cap.pos = (x + self.cap.size / 2, y)
        x += self.cap.size + gap
        if self.suffix:
            self.suffix.pos = (x, y)

    def draw(self):
        for part in (self.prefix, self.cap, self.suffix):
            if part:
                part.draw()


def _scaled_font_size(reference_size):
    return reference_size * fontsize / 60


# Create a monitor (optional, avoids warnings)

_PARTICIPANT_TEXT = {
    "en": {
        "pleasure_question": "Did you feel a pleasurable sensation?",
        "annoyance_question": "Did this vibration feel annoying or painful?",
        "no": "No",
        "yes": "Yes",
        "pain_option": "Painful / annoying",
        "intensity_question": "How pleasurable was the vibration?",
        "not_at_all": "Not at all",
        "extremely": "Extremely",
        "vas_left": "move left",
        "vas_right": "move right",
        "vas_confirm": "confirm",
        "annoyance_threshold_ready": (
            "In this part of the experiment, you will receive vibrations.\n\n"
            "We want to identify intensities that feel annoying or painful "
            "so they can be avoided later. After each vibration, press LEFT "
            "if it was not annoying or painful (No), or RIGHT if it was "
            "annoying or painful (Yes). Answer based on how you experienced "
            "the vibration, even if you are unsure.\n\n"
            "If you want to stop the experiment, press E. If stimulation "
            "causes an orgasm, press O to pause; then press S to continue "
            "or E to stop.\n\nPress SPACE or ENTER when ready."
        ),
        "pleasure_threshold_ready": (
            "After each vibration, use LEFT for not pleasurable or RIGHT "
            "for pleasurable. If the vibration was painful or annoying but "
            "you want to continue, press DOWN (↓).\n\n"
            "If you feel pain or discomfort and want to "
            "stop, press E. If you have an orgasm, press O to pause; press "
            "S to resume or E to stop.\n\nPress SPACE or ENTER when ready."
        ),
        "final_ready": (
            "After each vibration, use LEFT or RIGHT to indicate whether "
            "the sensation was pleasurable (← No, Yes →). If it was painful "
            "or annoying but you want to continue, press DOWN (↓). If you "
            "feel pain or discomfort and want to stop, press E. If you have an "
            "orgasm, press O to pause; press S to resume or E to stop.\n\n"
            "Rate how PLEASURABLE the vibration was (not how strong) with LEFT/RIGHT and "
            "confirm with UP.\n\nPress SPACE or ENTER when ready."
        ),
        "control_banner": "Press O to report an orgasm\nPress E to stop",
        "pause_message": "Orgasm recorded.\nTake your time, then press S to continue.",
        "resume_question": (
            "Orgasm ended.\n"
            "Do you want to resume the experiment or end it?\n\n"
            "← No, end          Yes, resume →"
        ),
        "quit_confirm": (
            "Are you sure you want to quit?\n"
            "This will end the experiment.\n\n"
            "← No, continue          Yes, quit →"
        ),
        "finished": (
            "OK, the experiment is finished!\n\n"
            "You can call an experimenter now :)\n\nThanks!"
        ),
        "arousal_question": "How sexually excited do you feel right now?",
        "reposition": (
            "You can now reposition the vibrator on the clitoris.\n\n"
            "Please readjust the vibrator only if it has changed position. "
            "Try to keep it in the same position for the whole duration of "
            "the experiment.\n\nPress ENTER to continue."
        ),
        "break": "You can take a break if you want.\nPress ENTER when you are ready to continue.",
        # ---- session intro (run_session_intro): pages the participant can
        # ---- page through with LEFT / RIGHT before the first vibration
        "intro_welcome": (
            "Welcome, and thank you for taking part!\n\n"
            "You are about to start an experiment about pleasure perception. "
            "In this experiment we will use a vibrator.\n\n"
            "If it is not already on, put the condom on the vibrator. Then "
            "position the vibrator on the clitoris, in a position you can "
            "keep for the whole experiment."
        ),
        "intro_task_experiment": (
            "In the first part of the experiment, you will receive "
            "vibrations on the clitoris.\n\n"
            "We want to identify intensities that feel annoying or painful, "
            "so they can be avoided later. After each vibration, you will "
            "tell us whether it was annoying or painful. Answer based on how "
            "you experienced the vibration, even if you are unsure.\n\n"
            "The later parts of the experiment are about pleasure; their "
            "instructions will be shown when you get there."
        ),
        "intro_keys_experiment": (
            "After each vibration, answer with the arrow keys:\n\n"
            "← LEFT = No, it was not annoying or painful\n"
            "→ RIGHT = Yes, it was annoying or painful\n\n"
            "At any time: E = stop the experiment,\n"
            "O = report an orgasm (the experiment pauses)."
        ),
        "intro_task_pilot": (
            "In this experiment, you will receive vibrations on the clitoris. "
            "The vibrations differ in intensity and in how long they "
            "last.\n\n"
            "After each vibration, you will tell us whether the sensation was "
            "PLEASURABLE, and then how pleasurable it was. Answer based on how "
            "you experienced the vibration, even if you are unsure."
        ),
        "intro_keys_pilot": (
            "After each vibration, answer with the arrow keys:\n\n"
            "← LEFT = No, it was not pleasurable\n"
            "→ RIGHT = Yes, it was pleasurable\n"
            "↓ DOWN = painful or annoying, but you want to continue\n\n"
            "Then you will rate how pleasurable it was on a scale.\n\n"
            "At any time: E = stop the experiment,\n"
            "O = report an orgasm (the experiment pauses)."
        ),
        "intro_practice_note": (
            "\n\nNow a short practice of these keys, without vibrations."
        ),
        "intro_ready": (
            "Remember: you can stop the experiment at any moment, for any "
            "reason, by pressing E.\n\n"
            "Are you ready to start?"
        ),
        "intro_excitement_note": (
            "\n\nFirst, we will ask how sexually excited you feel right now."
        ),
        "intro_back": "back",
        "intro_next": "next",
        "intro_practice": "start the practice",
        "intro_start": "start",
    },
    "it": {
        "pleasure_question": "Hai provato una sensazione piacevole?",
        "annoyance_question": "Questa vibrazione è stata fastidiosa o dolorosa?",
        "no": "No",
        "yes": "Sì",
        "pain_option": "Ho provato dolore/fastidio \n (continua l'esperimento)",
        "intensity_question": "Quanto è stata piacevole la vibrazione?",
        "not_at_all": "Per niente",
        "extremely": "Estremamente",
        "vas_left": "sposta a sinistra",
        "vas_right": "sposta a destra",
        "vas_confirm": "conferma",
        "annoyance_threshold_ready": (
            "In questa parte dell'esperimento riceverai vibrazioni sulla "
            "clitoride.\n\n"
            "Vogliamo capire quali intensità risultano fastidiose o "
            "dolorose, così da poterle evitare nella parte successiva.\n "
            "Dopo ogni vibrazione, usa la tastiera e premi la freccetta SINISTRA se non è stata fastidiosa "
            "o dolorosa (← No) e DESTRA se è stata fastidiosa o dolorosa "
            "(Sì →).\n Rispondi in base a come hai percepito la vibrazione, "
            "anche se non sei sicur*.\n\n"
            "Se vuoi interrompere l'esperimento, premi E. \nNel caso la "
            "stimolazione causasse un orgasmo, premi O."
            "\n\nPremi INVIO quando sei pront*.\n Inizieremo con una prova dei comandi per controllare che le istruzioni siano chiare"
        ),
        "pleasure_threshold_ready": (
            "In questa parte dell'esperimento testeremo la tua percezione del piacere \n"
            "Anche qui, riceverai delle vibrazioni sulla clitoride - questa volta però dovrai indicare se la sensazione è stata PIACEVOLE.\n\n "
            "Dopo ogni vibrazione, usa SINISTRA se la sensazione non è stata "
            "piacevole o DESTRA se è stata piacevole. \nSe la vibrazione è "
            "stata dolorosa o fastidiosa ma vuoi continuare, premi GIÙ (↓). "
            "\nCome prima, se provi dolore o "
            "fastidio e vuoi INTERROMPERE, premi E. \nSe hai un orgasmo, premi "
            "O per mettere in pausa..\n\n"
            "\n\nPremi INVIO quando sei pront*.\n Come prima, faremo delle prove sui comandi"
        ),
        "final_ready": (
            "Dopo ogni vibrazione, usa SINISTRA o DESTRA per indicare se la "
            "sensazione è stata piacevole (← No, Sì →). Se è stata dolorosa "
            "o fastidiosa ma vuoi continuare, premi GIÙ (↓). Se provi dolore o "
            "fastidio e vuoi interrompere, premi E. Se hai un orgasmo, premi "
            "O per mettere in pausa; poi premi S per riprendere o E per "
            "terminare.\n\n"
            "Valuta quanto è stata PIACEVOLE la vibrazione (non quanto forte) con "
            "SINISTRA/DESTRA e conferma con SU.\n\nPremi INVIO quando sei pronta/o."
        ),
        "control_banner": "Premi O per segnalare un orgasmo\nPremi E per interrompere",
        "pause_message": "Orgasmo registrato.\nQuando vuoi, premi S per continuare.",
        "resume_question": (
            "Orgasmo terminato.\n"
            "Vuoi riprendere l'esperimento o terminarlo?\n\n"
            "← No, termina          Sì, riprendi →"
        ),
        "quit_confirm": (
            "Vuoi davvero uscire?\n"
            "L'esperimento verrà terminato.\n\n"
            "← No, continua          Sì, esci →"
        ),
        "finished": (
            "Ok, l'esperimento è finito!\n\n"
            "Ora puoi chiamare chi conduce l'esperimento :)\n\nGrazie!"
        ),
        "arousal_question": "Quanto ti senti eccitat* sessualmente in questo momento?",
        "reposition": (
            "Ora puoi riposizionare il vibratore sulla clitoride.\n\n"
            "Sistema il vibratore solo se si è spostato. Cerca di mantenerlo "
            "nella stessa posizione per tutta la durata dell'esperimento."
            "\n\nPremi INVIO per continuare."
        ),
        "break": "Puoi fare una pausa se vuoi.\nPremi INVIO quando vuoi continuare.",
        # ---- introduzione (run_session_intro)
        "intro_welcome": (
            "Benvenut*, e grazie per partecipare!\n\n"
            "Stai per iniziare un esperimento sulla percezione del piacere. "
            "In questo esperimento useremo un vibratore.\n\n"
            "Se non è già presente, metti il preservativo sul vibratore. Poi "
            "posiziona il vibratore sulla clitoride, in una posizione che "
            "puoi mantenere per tutta la durata dell'esperimento."
        ),
        "intro_task_experiment": (
            "Nella prima parte dell'esperimento riceverai vibrazioni sulla "
            "clitoride.\n\n"
            "Vogliamo capire quali intensità risultano fastidiose o "
            "dolorose, così da poterle evitare nella parte successiva. Dopo "
            "ogni vibrazione ci dirai se è stata fastidiosa o dolorosa. "
            "Rispondi in base a come hai percepito la vibrazione, anche se "
            "non sei sicur*.\n\n"
            "Le parti successive dell'esperimento riguardano il piacere; le "
            "istruzioni ti verranno mostrate quando ci arriverai."
        ),
        "intro_keys_experiment": (
            "Dopo ogni vibrazione, rispondi con le frecce della tastiera:\n\n"
            "← SINISTRA = No, non è stata fastidiosa o dolorosa\n"
            "→ DESTRA = Sì, è stata fastidiosa o dolorosa\n\n"
            "In qualsiasi momento: E = interrompere l'esperimento,\n"
            "O = segnalare un orgasmo (l'esperimento va in pausa)."
        ),
        "intro_task_pilot": (
            "In questo esperimento riceverai vibrazioni sulla clitoride. Le "
            "vibrazioni cambiano di intensità e di durata.\n\n"
            "Dopo ogni vibrazione ci dirai se la sensazione è stata "
            "PIACEVOLE, e poi quanto è stata piacevole. Rispondi in base a "
            "come hai percepito la vibrazione, anche se non sei sicur*."
        ),
        "intro_keys_pilot": (
            "Dopo ogni vibrazione, rispondi con le frecce della tastiera:\n\n"
            "← SINISTRA = No, non è stata piacevole\n"
            "→ DESTRA = Sì, è stata piacevole\n"
            "↓ GIÙ = dolorosa o fastidiosa, ma vuoi continuare\n\n"
            "Poi valuterai su una scala quanto è stata piacevole.\n\n"
            "In qualsiasi momento: E = interrompere l'esperimento,\n"
            "O = segnalare un orgasmo (l'esperimento va in pausa)."
        ),
        "intro_practice_note": (
            "\n\nOra proviamo questi tasti, senza vibrazioni."
        ),
        "intro_ready": (
            "Ricorda: puoi interrompere l'esperimento in qualsiasi momento, "
            "per qualsiasi motivo, premendo E.\n\n"
            "Sei pront* per iniziare?"
        ),
        "intro_excitement_note": (
            "\n\nPer prima cosa ti chiederemo quanto ti senti eccitat* "
            "sessualmente in questo momento."
        ),
        "intro_back": "indietro",
        "intro_next": "avanti",
        "intro_practice": "inizia la prova",
        "intro_start": "inizia",
    },
}


_KEY_ARROWS = {"LEFT": "←", "RIGHT": "→", "UP": "↑", "DOWN": "↓",
               "SINISTRA": "←", "DESTRA": "→", "SU": "↑", "GIÙ": "↓"}
_KEY_WORDS = re.compile(r"\b(" + "|".join(_KEY_ARROWS) + r")\b")


def add_arrows(text):
    """'press LEFT' -> 'press LEFT (←)' for every arrow-key name (EN and IT,
    upper case), unless that arrow is already next to the word, e.g.
    'DOWN (↓)' or '← LEFT = No'."""
    def replace(match):
        word, arrow = match.group(1), _KEY_ARROWS[match.group(1)]
        before = text[:match.start()].rstrip()[-1:]
        after = text[match.end():].lstrip(" \u00a0(")[:1]
        if arrow in (before, after):
            return word
        return f"{word}\u00a0({arrow})"  # no-break space: never split

    return _KEY_WORDS.sub(replace, text)


def participant_text(key, language="en"):
    if language not in _PARTICIPANT_TEXT:
        raise ValueError("language must be 'en' or 'it'.")
    try:
        return add_arrows(_PARTICIPANT_TEXT[language][key])
    except KeyError as exc:
        raise ValueError(f"Unknown participant text key: {key}") from exc


INTRO_TASKS = ("experiment", "pilot")


def intro_pages(task, language="en", practice=True, excitement=True):
    """The four session-intro pages: welcome + vibrator, the task, the keys
    (+ practice announcement), the reminder that E stops at any time."""
    if task not in INTRO_TASKS:
        raise ValueError(f"task must be one of {INTRO_TASKS}.")
    keys = participant_text(f"intro_keys_{task}", language)
    if practice:
        keys += participant_text("intro_practice_note", language)
    ready = participant_text("intro_ready", language)
    if excitement:
        ready += participant_text("intro_excitement_note", language)
    return [participant_text("intro_welcome", language),
            participant_text(f"intro_task_{task}", language), keys, ready]


INTRO_KEYS_PAGE = 2  # index of the keys page: moving on from it runs the practice


def intro_page_stims(win, pages, page, hint_height, language="en",
                     practice_pending=False):
    """What one intro page shows: the text (same size as every other screen),
    [←] back in the bottom-left and "next / start the practice / start [→]"
    in the bottom-right corner (like [E] / [O] at the top), and "n / 4"
    between them. hint_height: ParticipantControls.hint_height(), so the
    arrows match [E] / [O]. Used by run_session_intro and tools/storyboard.py."""
    body = visual.TextStim(
        win, text=pages[page], color=TEXT_COLOR, colorSpace="rgb255",
        height=_scaled_font_size(fontsize), wrapWidth=_scaled_font_size(1800),
        font=font_type,
    )
    if page == len(pages) - 1:
        next_label = participant_text("intro_start", language)
    elif page == INTRO_KEYS_PAGE and practice_pending:
        next_label = participant_text("intro_practice", language)
    else:
        next_label = participant_text("intro_next", language)
    stims = [body]
    forward = KeyHint(win, f"{next_label} →", "right", hint_height, TEXT_COLOR,
                      font=font_type, key="→", vertical="bottom")
    stims.append(forward)
    if page > 0:
        stims.append(KeyHint(
            win, f"← {participant_text('intro_back', language)}", "left",
            hint_height, TEXT_COLOR, font=font_type, key="←", vertical="bottom"))
    stims.append(visual.TextStim(
        win, text=f"{page + 1} / {len(pages)}", color=TEXT_COLOR,
        colorSpace="rgb255", height=hint_height, font=font_type,
        pos=(0, forward.y),
    ))
    return stims

def run_session_intro(display, subject, language="en", task="experiment",
                      practice=None, excitement=True, phase="instructions"):
    """Instructions before the first vibration, on four pages the participant
    can go back and forth through (LEFT = back, RIGHT / ENTER = next).

    practice: callable run when the participant moves on from the keys page
    for the first time (e.g. run_participant_practice); None = no practice.
    Going back to the keys page afterwards does not repeat the practice.
    excitement: the last page announces the excitement question that follows.
    """
    from .participant_controls import get_participant_controls

    display = as_display(display)
    win = display.win
    controls = get_participant_controls(win, subject, language)
    pages = intro_pages(task, language, practice=practice is not None,
                        excitement=excitement)
    page, practised = 0, False
    while True:
        controls.set_context(phase, f"page {page + 1}")
        practice_pending = practice is not None and not practised
        for stim in intro_page_stims(win, pages, page, controls.hint_height(),
                                     language, practice_pending):
            stim.draw()
        controls.draw()
        win.flip()
        keys = event.waitKeys(
            keyList=["left", "right", "return", "space", "escape", "o", "e"])
        controls.process_keys(keys, fixation=display.fixation)
        if "escape" in keys:
            raise KeyboardInterrupt("Experiment aborted during the instructions.")
        if "left" in keys:
            page = max(0, page - 1)
        elif {"right", "return", "space"}.intersection(keys):
            if page == INTRO_KEYS_PAGE and practice_pending:
                practice()
                practised = True
            if page == len(pages) - 1:
                return
            page += 1


def psycho_stuff(
    question_text=None,
    instruction_text=None,
    language="en",
):
    if language not in {"en", "it"}:
        raise ValueError("language must be 'en' or 'it'.")

    translations = {
        key: participant_text(key, language)
        for key in (
            "pleasure_question",
            "no",
            "yes",
            "intensity_question",
            "not_at_all",
            "extremely",
            "vas_left",
            "vas_right",
            "vas_confirm",
        )
    }
    if question_text is None:
        question_text = translations["pleasure_question"]
    if instruction_text is None:
        instruction_text = ""  # set before every ready screen

    
    # Create a PsychoPy window
    win = visual.Window(
    #    size= (500, 500),
        color=_BACKGROUND_COLOR,
        colorSpace="rgb255",
        units="pix",
        monitor="testMonitor",  # Avoids monitor warnings
        screen = 1,
        fullscr=True
    )
    # fixation cross:
    fixation = visual.TextStim(
        win,
        text='+',
        color=TEXT_COLOR,
        colorSpace="rgb255",
        height=_scaled_font_size(80),
        pos=(0, 0)
    )
    
    quality_question = visual.TextStim(
        win,
        text=question_text,
        color=TEXT_COLOR,
        colorSpace="rgb255",
        height=_scaled_font_size(fontsize),
        pos=(0, +200),
        wrapWidth=_scaled_font_size(1800),
        font=font_type
    )

    # answer options: boxed key above the word
    label_height = _scaled_font_size(fontsize)
    no_label = KeyLabel(win, f"←\n{translations['no']}", (-RESPONSE_LABEL_X, -100),
                        label_height, TEXT_COLOR, font=font_type)
    yes_label = KeyLabel(win, f"→\n{translations['yes']}", (RESPONSE_LABEL_X, -100),
                         label_height, TEXT_COLOR, font=font_type)
    # DOWN = painful/annoying (response 1000); pleasure responses only.
    pain_label = KeyLabel(win, f"↓\n{participant_text('pain_option', language)}",
                          (0, -300), label_height, TEXT_COLOR, font=font_type,
                          wrapWidth=_scaled_font_size(1800))
    intensity_question = visual.TextStim(
        win,
        text=translations["intensity_question"],
        color=TEXT_COLOR,
        colorSpace="rgb255",
        height=_scaled_font_size(fontsize),
        pos=(0, 250),
        wrapWidth=_scaled_font_size(1800),
        font=font_type,
    )
    intensity_scale = visual.Slider(
        win=win,
        size=(1200, 60),
        pos=(0, -150),
        units="pix",
        labels=[translations["not_at_all"], translations["extremely"]],
        ticks=(0, 100),
        granularity=1,
        style="rating",
        color=TEXT_COLOR,
        colorSpace="rgb255",
        lineColor=TEXT_COLOR,
        labelHeight=_scaled_font_size(fontsize),
        markerColor=VAS_MARKER_COLOR,
        font=font_type,
    )
    intensity_scale.marker.size = (18, 30)
    # white outline so the dark-red cursor stands out on the background
    # (colour changes only touch the fill, so the outline stays)
    intensity_scale.marker.lineColor = "white"
    intensity_scale.marker.lineWidth = 3
    # VAS controls as boxed keys instead of a sentence
    intensity_instruction = KeyRow(
        win,
        [("←", translations["vas_left"]), ("→", translations["vas_right"]),
         ("↑", translations["vas_confirm"])],
        y=-440, height=_scaled_font_size(fontsize - 20), color=TEXT_COLOR,
        font=font_type,
    )

    ready_text = visual.TextStim(
        win,
        text=instruction_text,
        color=TEXT_COLOR,
        colorSpace="rgb255",
        height=_scaled_font_size(fontsize),
        wrapWidth=_scaled_font_size(1800),
        font=font_type
    )

    return Display(
        win,
        fixation,
        quality_question,
        no_label,
        yes_label,
        ready_text,
        pain_label,
        intensity_question,
        intensity_scale,
        intensity_instruction,
    )


def show_break_review(
    win,
    title,
    message,
    threshold=None,
    minimum=None,
    maximum=None,
    language="en",
    value_label="threshold",
    automatic_mode=False,
    subject="unknown",
    phase="break",
    trial_number="",
):
    """Show a participant break screen and handle experimenter review in terminal."""
    from .participant_controls import get_participant_controls

    if language not in {"en", "it"}:
        raise ValueError("language must be 'en' or 'it'.")
    if threshold is not None and (
        minimum is None or maximum is None or minimum > maximum
    ):
        raise ValueError("A valid minimum/maximum range is required for overrides.")

    text = visual.TextStim(
        win,
        text=participant_text("break", language),
        color=TEXT_COLOR,
        colorSpace="rgb255",
        height=_scaled_font_size(fontsize),
        wrapWidth=_scaled_font_size(1000),
        font=font_type,
    )
    controls = get_participant_controls(win, subject, language)
    controls.set_context(phase, trial_number)
    while True:
        text.draw()
        controls.draw()
        win.flip()
        keys = event.waitKeys(keyList=["return", "escape", "o", "e"])
        try:
            controls.process_keys(keys)
        except KeyboardInterrupt:
            return False, None
        if "escape" in keys:
            return False, None
        if "return" in keys:
            break
    if automatic_mode:
        print(f"Automatic mode: experimenter review skipped after {title}.")
        return True, threshold

    while True:
        options = "ENTER: continue, Q: stop"
        if threshold is not None:
            options += f", M: enter a manual {value_label}"
        choice = input(
            f"\nExperimenter review — {title}\n{message}\n"
            f"{options}: "
        ).strip().lower()
        if choice in {"q", "quit", "stop"}:
            return False, None
        if choice in {"", "enter", "space"}:
            return True, threshold
        if choice == "m" and threshold is not None:
            while True:
                raw_value = input(
                    f"Enter {value_label} ({minimum:.3f}–{maximum:.3f}), "
                    "or press ENTER to keep the estimate: "
                ).strip()
                if not raw_value:
                    break
                try:
                    selected = float(raw_value)
                except ValueError:
                    print("Enter a valid number.")
                    continue
                if not math.isfinite(selected) or not minimum <= selected <= maximum:
                    print(
                        f"{value_label.capitalize()} must be between {minimum:.3f} "
                        f"and {maximum:.3f}."
                    )
                    continue
                return True, selected
        else:
            print(f"Choose ENTER to continue, Q to stop, or M to set {value_label}.")


def run_participant_practice(display, subject, language="en", mode="annoyance",
                             standalone=False):
    """Practice response keys without delivering a vibration.

    mode="annoyance": pain question, plus the E (stop) and O (orgasm) keys.
    mode="pleasure": announces that the question changed, then practises
    the pleasure Yes/No answers.
    standalone=True (pleasure mode, e.g. the duration pilot, where no
    annoyance stage came first): no "the question has changed" screen, and
    the E (stop) and O (orgasm) keys are practised too.
    """
    if language not in {"en", "it"}:
        raise ValueError("language must be 'en' or 'it'.")
    if mode not in {"annoyance", "pleasure"}:
        raise ValueError("mode must be 'annoyance' or 'pleasure'.")
    from .participant_controls import get_participant_controls

    display = as_display(display)
    win, fixation, quality_question = (
        display.win, display.fixation, display.quality_question)
    no_label, yes_label, pain_label = (
        display.no_label, display.yes_label, display.pain_label)
    controls = get_participant_controls(win, subject, language)
    controls.set_context(f"{mode} practice", "")
    # Same look as the real trials (run_trial): neutral white labels.
    no_label.color = "linen"
    yes_label.color = "linen"
    pain_label.color = "linen"
    show_pain_option = mode == "pleasure"
    original_question = quality_question.text
    quality_question.text = participant_text(f"{mode}_question", language)
    text = visual.TextStim(
        win,
        text="",
        color=TEXT_COLOR,
        colorSpace="rgb255",
        height=_scaled_font_size(fontsize),
        wrapWidth=_scaled_font_size(1800),
        font=font_type,
        pos=(0, +350),
    )
    copy = {
        "en": {
            "correct": "Correct. Press ENTER to continue.",
            "wrong_quit": (
                "To stop the experiment, press E. Press ENTER to try again."
            ),
            "wrong_pain_yes": (
                "To report that the vibration was annoying or painful, press "
                "RIGHT. Press ENTER to try again."
            ),
            "wrong_pain_no": (
                "If the vibration was not annoying or painful, report No "
                "with LEFT. Press ENTER to try again."
            ),
            "pain_down": (
                "Imagine the vibration was painful or annoying, but you "
                "want to continue. Which key should you press?"
            ),
            "wrong_pain_down": (
                "To report pain or annoyance without stopping the "
                "experiment, press DOWN. Press ENTER to try again."
            ),
            "wrong_yes": (
                "To report a pleasurable sensation, press RIGHT. "
                "Press ENTER to try again."
            ),
            "wrong_no": (
                "If you felt a vibration but no pleasure, report No with "
                "LEFT. Press ENTER to try again."
            ),
            "wrong_orgasm": (
                "Press O to pause and report an orgasm; then press S to "
                "resume. Press ENTER to try again."
            ),
            "pain_yes": (
                "Imagine the vibration felt annoying or painful, but you "
                "want to continue. Which key should you press?"
            ),
            "pain_no": (
                "Imagine you felt the vibration, but it was not annoying or "
                "painful. Which key should you press?"
            ),
            "pain_quit": (
                "Imagine you felt pain and want to stop the experiment. "
                "Which key should you press?"
            ),
            "pleasure_intro": (
                "The question has changed.\n\n"
                "From now on, after each vibration you will be asked whether "
                "you felt a PLEASURABLE sensation, not whether it was "
                "painful.\n\n"
                "← LEFT = No          → RIGHT = Yes\n"
                "↓ DOWN = painful or annoying (the experiment continues)\n\n"
                "Let's practise. Press ENTER to continue."
            ),
            "pleasure_yes": (
                "Imagine you felt pleasure after this trial. Which key "
                "should you press?"
            ),
            "vibration_no": (
                "Imagine you felt a vibration, but it was not pleasurable. "
                "Which key reports No?"
            ),
            "orgasm": (
                "Imagine you are having an orgasm. Press O to pause the "
                "experiment, then press S to resume."
            ),
            "complete": "Practice complete. Press ENTER to continue.",
        },
        "it": {
            "correct": "Esatto. Premi INVIO per continuare.",
            "wrong_quit": (
                "Per interrompere l'esperimento, premi E. Premi INVIO per "
                "riprovare."
            ),
            "wrong_pain_yes": (
                "Per indicare che la vibrazione è stata fastidiosa o "
                "dolorosa, premi DESTRA. Premi INVIO per riprovare."
            ),
            "wrong_pain_no": (
                "Se la vibrazione non è stata fastidiosa o dolorosa, indica "
                "No con SINISTRA. Premi INVIO per riprovare."
            ),
            "pain_down": (
                "Immagina che la vibrazione sia stata dolorosa o fastidiosa, "
                "ma di voler continuare. Quale tasto devi premere?"
            ),
            "wrong_pain_down": (
                "Per segnalare dolore o fastidio senza interrompere "
                "l'esperimento, premi GIÙ. Premi INVIO per riprovare."
            ),
            "wrong_yes": (
                "Per indicare una sensazione piacevole, premi DESTRA. "
                "Premi INVIO per riprovare."
            ),
            "wrong_no": (
                "Se hai sentito una vibrazione ma non piacere, indica No "
                "con SINISTRA. Premi INVIO per riprovare."
            ),
            "wrong_orgasm": (
                "Premi O per mettere in pausa e segnalare un orgasmo; poi "
                "premi S per riprendere. Premi INVIO per riprovare."
            ),
            "pain_yes": (
                "Immagina che la vibrazione sia stata fastidiosa o dolorosa, "
                "ma di voler continuare. Quale tasto devi premere?"
            ),
            "pain_no": (
                "Immagina di aver sentito la vibrazione, ma che non sia stata "
                "fastidiosa o dolorosa. Quale tasto devi premere?"
            ),
            "pain_quit": (
                "Immagina di aver provato dolore e di voler interrompere "
                "l'esperimento. Quale tasto devi premere?"
            ),
            "pleasure_intro": (
                "La domanda è cambiata.\n\n"
                "D'ora in poi, dopo ogni vibrazione ti verrà chiesto se hai "
                "provato una sensazione PIACEVOLE, non se è stata "
                "dolorosa.\n\n"
                "← SINISTRA = No          → DESTRA = Sì\n"
                "↓ GIÙ = dolorosa o fastidiosa (l'esperimento continua)\n\n"
                "Facciamo una prova. Premi INVIO per continuare."
            ),
            "pleasure_yes": (
                "Immagina di aver provato piacere dopo questa prova. Quale "
                "tasto devi premere?"
            ),
            "vibration_no": (
                "Immagina di aver sentito una vibrazione, ma non una "
                "sensazione piacevole. Quale tasto devi premere?"
            ),
            "orgasm": (
                "Immagina di avere un orgasmo. Premi O per mettere in pausa "
                "l'esperimento, poi premi S per riprendere."
            ),
            "complete": "Esercitazione completata. Premi INVIO per continuare.",
        },
    }[language]
    copy = {key: add_arrows(text) for key, text in copy.items()}

    def show(message, pos=(0, 350)):
        text.text = message
        text.italic = False
        text.pos = pos
        text.draw()
        controls.draw()
        win.flip()

    def show_response_practice(message):
        text.text = message
        text.pos = (0, 350)
        # "Imagine ..." prompts in italics, to set them apart from the task.
        text.italic = True
        text.draw()
        quality_question.draw()
        no_label.draw()
        yes_label.draw()
        if show_pain_option:
            pain_label.draw()
        controls.draw()
        win.flip()

    def continue_after_feedback(message, pos=(0, 350)):
        while True:
            show(message, pos)
            keys = event.waitKeys(
                keyList=["return", "space", "escape", "e", "o"]
            )
            normalized = {str(key).lower() for key in keys}
            # Practice: E never ends the session; Escape is the
            # experimenter's emergency stop.
            if "escape" in normalized:
                controls.process_keys(["escape"], fixation=fixation)
            if "o" in normalized:
                controls.practice_orgasm_pause(fixation=fixation)
            if normalized.intersection({"return", "space"}):
                return

    def ask_key(question, expected, retry_message):
        while True:
            show_response_practice(question)
            keys = event.waitKeys(
                keyList=["left", "right", "down", "o", "e", "escape"]
            )
            normalized = {str(key).lower() for key in keys}
            if expected in normalized:
                if expected == "o":
                    controls.practice_orgasm_pause(fixation=fixation)
                continue_after_feedback(copy["correct"])
                return
            if "o" in normalized:
                controls.practice_orgasm_pause(fixation=fixation)
                continue
            if "escape" in normalized:
                controls.process_keys(["escape"], fixation=fixation)
            # A wrong key (including E) only shows the retry message.
            continue_after_feedback(retry_message)

    try:
        if mode == "annoyance":
            ask_key(copy["pain_yes"], "right", copy["wrong_pain_yes"])
            ask_key(copy["pain_no"], "left", copy["wrong_pain_no"])
            ask_key(copy["pain_quit"], "e", copy["wrong_quit"])
            ask_key(copy["orgasm"], "o", copy["wrong_orgasm"])
        else:
            if not standalone:
                continue_after_feedback(copy["pleasure_intro"], pos=(0, 0))
            ask_key(copy["pleasure_yes"], "right", copy["wrong_yes"])
            ask_key(copy["vibration_no"], "left", copy["wrong_no"])
            ask_key(copy["pain_down"], "down", copy["wrong_pain_down"])
            if standalone:
                ask_key(copy["pain_quit"], "e", copy["wrong_quit"])
                ask_key(copy["orgasm"], "o", copy["wrong_orgasm"])
        continue_after_feedback(copy["complete"])
    finally:
        quality_question.text = original_question


def run_vas_practice(display, subject, language="en", standalone=False):
    """Practice pleasure-intensity ratings when the VAS is introduced.

    standalone=True (duration pilot, where the scale is used from the first
    trial): the intro does not say "from now on".
    """
    if language not in {"en", "it"}:
        raise ValueError("language must be 'en' or 'it'.")
    from .participant_controls import get_participant_controls

    display = as_display(display)
    win, fixation = display.win, display.fixation
    intensity_question, intensity_scale, intensity_instruction = (
        display.intensity_question, display.intensity_scale,
        display.intensity_instruction)
    controls = get_participant_controls(win, subject, language)
    controls.set_context("VAS practice", "")
    copy = {
        "en": {
            "intro": (
                "From now on, after the Yes/No answer you will also rate how "
                "PLEASURABLE the vibration was (not how strong it was), from "
                "\"Not at all\" to \"Extremely\".\n\n"
                "The keys to use are shown under the scale.\n\n"
                "Let's practise. Press ENTER to continue."
            ),
            "strong": (
                "Imagine a very strong vibration that was not pleasurable."
            ),
            "faint": (
                "Imagine a very faint vibration that was very pleasurable."
            ),
            "recorded": "Recorded value: {rating}/100. Press ENTER to continue.",
            "retry": (
                "The faint but very pleasurable vibration should be rated as "
                "more pleasurable than the strong but not pleasurable one: "
                "the scale is about pleasure, not about how strong the "
                "vibration was. Press ENTER to practise both ratings again."
            ),
            "complete": "Practice complete. Press ENTER to continue.",
            "intro_standalone": (
                "After each Yes/No answer you will also rate how PLEASURABLE "
                "the vibration was (not how strong it was), from "
                "\"Not at all\" to \"Extremely\".\n\n"
                "The keys to use are shown under the scale.\n\n"
                "Let's practise. Press ENTER to continue."
            ),
        },
        "it": {
            "intro": (
                "D'ora in poi, dopo la risposta Sì/No valuterai anche quanto "
                "è stata PIACEVOLE la vibrazione (non quanto è stata forte), "
                "da \"Per niente\" a \"Estremamente\".\n\n"
                "I tasti da usare sono indicati sotto la scala.\n\n"
                "Facciamo una prova. Premi INVIO per continuare."
            ),
            "strong": (
                "Immagina una vibrazione molto forte ma non piacevole."
            ),
            "faint": (
                "Immagina una vibrazione molto lieve ma molto piacevole."
            ),
            "recorded": "Valore registrato: {rating}/100. Premi INVIO per continuare.",
            "retry": (
                "La vibrazione lieve ma molto piacevole dovrebbe essere "
                "valutata più piacevole di quella forte ma non piacevole: la "
                "scala riguarda il piacere, non la forza della vibrazione. "
                "Premi INVIO per riprovare entrambe le valutazioni."
            ),
            "complete": "Esercitazione completata. Premi INVIO per continuare.",
            "intro_standalone": (
                "Dopo ogni risposta Sì/No valuterai anche quanto è stata "
                "PIACEVOLE la vibrazione (non quanto è stata forte), da "
                "\"Per niente\" a \"Estremamente\".\n\n"
                "I tasti da usare sono indicati sotto la scala.\n\n"
                "Facciamo una prova. Premi INVIO per continuare."
            ),
        },
    }[language]
    copy = {key: add_arrows(text) for key, text in copy.items()}
    feedback = visual.TextStim(
        win,
        text="",
        color=TEXT_COLOR,
        colorSpace="rgb255",
        height=_scaled_font_size(fontsize),
        wrapWidth=_scaled_font_size(1800),
        font=font_type,
    )

    def wait_for_enter(message):
        feedback.text = message
        while True:
            feedback.draw()
            controls.draw()
            win.flip()
            keys = event.waitKeys(
                keyList=["return", "space", "e", "o", "escape"]
            )
            normalized = {str(key).lower() for key in keys}
            # Practice: E never ends the session; Escape still aborts.
            if "escape" in normalized:
                controls.process_keys(["escape"], fixation=fixation)
            if "o" in normalized:
                controls.practice_orgasm_pause(fixation=fixation)
            if normalized.intersection({"return", "space"}):
                return

    # Same layout as the Yes/No practice: the "Imagine ..." scenario in italics
    # at the top, the real rating question (upright) above the scale.
    scenario = visual.TextStim(
        win, text="", color=TEXT_COLOR, colorSpace="rgb255",
        height=_scaled_font_size(fontsize), wrapWidth=_scaled_font_size(1800),
        font=font_type, pos=(0, 400), italic=True,
    )
    real_question = participant_text("intensity_question", language)

    def rate_vibration(prompt, trial_number):
        controls.set_context("VAS practice", trial_number)
        rating = 0
        intensity_scale.reset()
        intensity_scale.setRating(rating)
        scenario.text = prompt
        intensity_question.text = real_question
        while True:
            scenario.draw()
            intensity_question.draw()
            intensity_scale.draw()
            intensity_instruction.draw()
            controls.draw()
            win.flip()
            keys = event.waitKeys(
                keyList=["left", "right", "up", "o", "e", "escape"]
            )
            normalized = {str(key).lower() for key in keys}
            # Practice: E never ends the session; Escape still aborts.
            if "escape" in normalized:
                controls.process_keys(["escape"], fixation=fixation)
            if "o" in normalized:
                controls.practice_orgasm_pause(fixation=fixation)
            if "left" in normalized:
                rating = max(0, rating - 1)
                intensity_scale.setRating(rating)
            elif "right" in normalized:
                rating = min(100, rating + 1)
                intensity_scale.setRating(rating)
            elif "up" in normalized:
                return rating

    wait_for_enter(copy["intro_standalone" if standalone else "intro"])
    while True:
        strong_rating = rate_vibration(copy["strong"], 1)
        wait_for_enter(copy["recorded"].format(rating=strong_rating))
        faint_rating = rate_vibration(copy["faint"], 2)
        wait_for_enter(copy["recorded"].format(rating=faint_rating))
        if faint_rating > strong_rating:  # pleasure, not vibration strength
            break
        wait_for_enter(copy["retry"])
    wait_for_enter(copy["complete"])