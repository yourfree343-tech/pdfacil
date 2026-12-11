"""Lectura en voz alta con las voces de Windows (SAPI 5, por COM)."""
_voice = None
_error = None

SVSF_ASYNC = 1
SVSF_PURGE = 2
SVSF_IS_NOT_XML = 16


def get():
    """Objeto SpVoice con voz en español si la hay; None si no se puede."""
    global _voice, _error
    if _voice is not None:
        return _voice
    try:
        import comtypes.client as cc
        v = cc.CreateObject("SAPI.SpVoice", dynamic=True)  # sin generar código (funciona en el .exe)
        voices = v.GetVoices()
        for i in range(voices.Count):
            t = voices.Item(i)
            # C0A = es-ES; otros 0x?0A son variantes del español
            lang = (t.GetAttribute("Language") or "").split(";")[0].strip().upper()
            if lang.endswith("0A"):
                v.Voice = t
                break
        _voice = v
    except Exception as e:  # sin SAPI o sin voces
        _error = str(e)
        _voice = None
    return _voice


def error():
    return _error


def voice_name():
    v = get()
    try:
        return v.Voice.GetDescription() if v else ""
    except Exception:
        return ""


def speak(text, rate=0):
    v = get()
    if v is None:
        return False
    v.Rate = max(-10, min(10, int(rate)))
    v.Speak(text, SVSF_ASYNC | SVSF_PURGE | SVSF_IS_NOT_XML)
    return True


def stop():
    v = _voice
    if v is not None:
        try:
            v.Speak("", SVSF_ASYNC | SVSF_PURGE)
        except Exception:
            pass


def speaking():
    v = _voice
    if v is None:
        return False
    try:
        return v.Status.RunningState == 2  # SRSEIsSpeaking
    except Exception:
        return False
