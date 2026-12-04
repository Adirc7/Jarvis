"""What the PC tools say, in each language (tools/desktop.py, gate.py).

The tools write their English replies themselves; for other languages each
reply carries a key and values ("say": ("note_saved", {"title": ...})), and
these phrases are used instead. Spoken Sinhala, as Friday talks, not written
Sinhala. A missing phrase falls back to the English reply.
"""

from __future__ import annotations

from typing import Any

PHRASES: dict[str, dict[str, str]] = {
    "si": {
        "opening": "{name} ඕපන් කරනවා.",
        "app_not_found": "Start menu එකේ {name} කියලා program එකක් හොයාගන්න බැරි වුණා.",
        "locking": "ස්ක්‍රීන් එක ලොක් කරනවා.",
        "sleeping": "තත්පර කීපයකින් පරිගණකය නිදි කරනවා.",
        "signing_out": "තත්පර කීපයකින් වින්ඩෝස් එකෙන් අයින් වෙනවා.",
        "restarting": "තත්පර {s}කින් පරිගණකය රීස්ටාට් වෙනවා. නවත්තන්න ඕනේ නම් ෂට්ඩවුන් එක නවත්තන්න කියන්න.",
        "shutting_down": "තත්පර {s}කින් පරිගණකය ඕෆ් වෙනවා. නවත්තන්න ඕනේ නම් ෂට්ඩවුන් එක නවත්තන්න කියන්න.",
        "shutdown_cancelled": "නැවැත්තුවා: පරිගණකය ඕෆ් වෙන්නේ නෑ.",
        "no_shutdown": "ඕෆ් වෙන්න හරි රීස්ටාට් වෙන්න හරි දෙයක් තියෙන්නේ නෑ.",
        "volume_up": "සද්දේ වැඩි කළා.",
        "volume_down": "සද්දේ අඩු කළා.",
        "volume_mute": "සද්දේ මියුට් කළා, නැත්නම් ආයේ දැම්මා.",
        "screenshot": "ස්ක්‍රීන්ෂොට් එක සේව් කළා.",
        "timer": "විනාඩි {minutes}කට ටයිමර් එක දැම්මා.",
        "timer_label": "විනාඩි {minutes}කට ටයිමර් එක දැම්මා: {label}.",
        "timer_finished": "ඒ ටයිමර් එක දැනටමත් ඉවරයි.",
        "timer_cancelled": "ටයිමර් එක නැවැත්තුවා.",
        "reminder_set_today": "අද {clock}ට මතක් කරන්නම්: {text}.",
        "reminder_set_tomorrow": "හෙට {clock}ට මතක් කරන්නම්: {text}.",
        "reminder_set": "{date} {clock}ට මතක් කරන්නම්: {text}.",
        "reminder_bad_time": "වෙලාව හරියට තේරුණේ නෑ. හවස පහයි තිහට වගේ කියන්න.",
        "reminder_past": "ඒ වෙලාව දැනටමත් පහු වෙලා.",
        "reminder_too_far": "ඒක අවුරුද්දකට වඩා ඈතයි.",
        "reminder_gone": "ඒ මතක් කිරීම දැනටමත් වෙලා ඉවරයි.",
        "reminder_removed": "ඒ මතක් කිරීම අයින් කළා.",
        "reminders_none": "මතක් කරන්න කිසි දෙයක් දාලා නෑ.",
        "reminders_list": "මතක් කිරීම් {n}ක් තියෙනවා: {items}.",
        "reminder_not_found": "ඒ මතක් කිරීම හොයාගන්න බැරි වුණා.",
        "reminder_which": "මතක් කිරීම් කීපයක් ගැළපෙනවා. අංකය කියන්න: {items}.",
        "reminder_cancelled": "මතක් කිරීම අයින් කළා: {text}.",
        "reminder_restored": "මතක් කිරීම ආයේ දැම්මා: {text}.",
        "note_saved": "නෝට් එක සේව් කළා: {title}.",
        "note_gone": "ඒ නෝට් එක දැන් එතන නෑ.",
        "note_removed": "නෝට් එක අයින් කළා. ජාවිස්ගේ රීසයිකල් ෆෝල්ඩර් එකේ තියෙනවා.",
        "not_found": "ජාවිස්ගේ ෆෝල්ඩර් එකේ ඒ ෆයිල් එක හොයාගන්න බැරි වුණා.",
        "already_recycled": "ඒක දැනටමත් රීසයිකල් ෆෝල්ඩර් එකේ තියෙන්නේ.",
        "moved": "{name} ජාවිස්ගේ රීසයිකල් ෆෝල්ඩර් එකට දැම්මා.",
        "cant_restore": "ඒක ආයේ තිබ්බ තැනට දාන්න බැරි වුණා.",
        "restored": "{name} ආයේ තිබ්බ තැනට දැම්මා.",
        "nothing_to_undo": "ආපහු හරවන්න දෙයක් නෑ.",
        "refused": "සමාවෙන්න, ඒක කරන්න මට බෑ.",
        "cancelled": "හරි, මම ඒක කළේ නෑ.",
        "at_the_laptop": "ඒකට ලැප්ටොප් එකේ ක්ලික් කරන්න ඕනේ, ඒ නිසා මම ඒක කළේ නෑ. ලැප්ටොප් එක ළඟදී ආයේ කියන්න.",
        "stopped": "නැවැත්තුවා.",
        "failed": "සමාවෙන්න, ඒක හරි ගියේ නෑ.",
        "unconfirmed": "මම උත්සාහ කළා, ඒත් ඒක වුණාද කියලා බලාගන්න බැරි වුණා.",
        "news_none": "දැන් ප්‍රවෘත්ති ගන්න බැරි වුණා. ඉන්ටර්නෙට් එක බලන්න.",
        "map_opened": "ප්‍රවෘත්ති සිතියම ඕපන් කළා: රටවල් {countries}ක ප්‍රවෘත්ති {n}ක්.",
        "weather_none": "දැන් කාලගුණය ගන්න බැරි වුණා. ඉන්ටර්නෙට් එක බලන්න.",
        "weather_map": "කාලගුණ සිතියම ඕපන් කළා: තැන් {n}ක්.",
        "board_shown": "බෝඩ් එකේ දැම්මා.",
        "matlab_ran": "කෝඩ් එක රන් කළා, ප්‍රතිඵල බෝඩ් එකේ තියෙනවා.",
        "matlab_failed": "කෝඩ් එක හරියට රන් වුණේ නෑ, එරර් එක බෝඩ් එකේ තියෙනවා.",
        "mcp_done": "{server} එකෙන් ඒක කළා.",
        "mcp_failed": "{server} එකට ඒක කරන්න බැරි වුණා.",
        "map_focus": "සිතියමේ {place} පෙන්නනවා.",
        "map_zoom_in": "ළං කළා.",
        "map_zoom_out": "ඈත් කළා.",
        "map_close": "සිතියම වැහුවා.",
        "map_layer": "සිතියමේ {layer} පෙන්නනවා.",
        "map_layer_unavailable": "මේ සිතියමේ කාලගුණ ලේයර් එක මාරු කරන්න බැරි වුණා. ලේයර් බොත්තම් තියෙන කාලගුණ සිතියම ඕපන් කරන්න කියන්න.",
        "map_which_layer": "මොන ලේයර් එකද? උෂ්ණත්වය, වලාකුළු, වැස්ස, සුළඟ, ආර්ද්‍රතාවය, වායු පීඩනය, "
                           "චන්ද්‍රිකා ඡායාරූපය, නැත්නම් වැසි රේඩාර් එක?",
        "map_which_place": "මොන තැනද පෙන්නන්න ඕනේ?",
        "map_not_found": "සිතියමේ පෙන්නන්න {place} හොයාගන්න බැරි වුණා.",
        "map_not_open": "මගේ වින්ඩෝ එකේ සිතියම ඕපන් කරලා නෑ. මුලින් ප්‍රවෘත්ති සිතියම හරි කාලගුණ සිතියම හරි ඉල්ලන්න.",
    },
    "ta": {
        "opening": "{name} திறக்கிறேன்.",
        "app_not_found": "Start மெனுவில் {name} என்ற நிரல் கிடைக்கவில்லை.",
        "locking": "திரையைப் பூட்டுகிறேன்.",
        "sleeping": "சில வினாடிகளில் கணினியை உறங்க வைக்கிறேன்.",
        "signing_out": "சில வினாடிகளில் Windows இலிருந்து வெளியேறுகிறேன்.",
        "restarting": "{s} வினாடிகளில் கணினி மறுதொடக்கம் ஆகும். நிறுத்த, ஷட்டவுனை ரத்து செய் என்று சொல்லுங்கள்.",
        "shutting_down": "{s} வினாடிகளில் கணினி அணையும். நிறுத்த, ஷட்டவுனை ரத்து செய் என்று சொல்லுங்கள்.",
        "shutdown_cancelled": "ரத்து செய்தேன்: கணினி இயங்கிக்கொண்டே இருக்கும்.",
        "no_shutdown": "காத்திருக்கும் ஷட்டவுன் அல்லது மறுதொடக்கம் எதுவும் இல்லை.",
        "volume_up": "ஒலியை அதிகரித்தேன்.",
        "volume_down": "ஒலியைக் குறைத்தேன்.",
        "volume_mute": "ஒலியை அணைத்தேன், அல்லது மீண்டும் இயக்கினேன்.",
        "screenshot": "திரைப்பிடிப்பைச் சேமித்தேன்.",
        "timer": "{minutes} நிமிடத்துக்கு டைமர் வைத்தேன்.",
        "timer_label": "{minutes} நிமிடத்துக்கு டைமர் வைத்தேன்: {label}.",
        "timer_finished": "அந்த டைமர் ஏற்கனவே முடிந்துவிட்டது.",
        "timer_cancelled": "டைமரை ரத்து செய்தேன்.",
        "reminder_set_today": "இன்று {clock} மணிக்கு நினைவூட்டுகிறேன்: {text}.",
        "reminder_set_tomorrow": "நாளை {clock} மணிக்கு நினைவூட்டுகிறேன்: {text}.",
        "reminder_set": "{date} அன்று {clock} மணிக்கு நினைவூட்டுகிறேன்: {text}.",
        "reminder_bad_time": "நேரம் சரியாகப் புரியவில்லை. 17:30 என்பது போலச் சொல்லுங்கள்.",
        "reminder_past": "அந்த நேரம் ஏற்கனவே கடந்துவிட்டது.",
        "reminder_too_far": "அது ஒரு வருடத்துக்கும் மேல் தொலைவில் உள்ளது.",
        "reminder_gone": "அந்த நினைவூட்டல் ஏற்கனவே முடிந்துவிட்டது.",
        "reminder_removed": "அந்த நினைவூட்டலை நீக்கினேன்.",
        "reminders_none": "எந்த நினைவூட்டலும் வைக்கப்படவில்லை.",
        "reminders_list": "{n} நினைவூட்டல்கள் உள்ளன: {items}.",
        "reminder_not_found": "அந்த நினைவூட்டல் கிடைக்கவில்லை.",
        "reminder_which": "ஒன்றுக்கு மேற்பட்ட நினைவூட்டல்கள் பொருந்துகின்றன. எண்ணைச் சொல்லுங்கள்: {items}.",
        "reminder_cancelled": "நினைவூட்டலை ரத்து செய்தேன்: {text}.",
        "reminder_restored": "நினைவூட்டலை மீண்டும் வைத்தேன்: {text}.",
        "note_saved": "குறிப்பைச் சேமித்தேன்: {title}.",
        "note_gone": "அந்தக் குறிப்பு இப்போது இல்லை.",
        "note_removed": "குறிப்பை நீக்கினேன். அது ஜார்விஸின் மறுசுழற்சி கோப்புறையில் உள்ளது.",
        "not_found": "ஜார்விஸின் கோப்புறையில் அந்தக் கோப்பைக் காணவில்லை.",
        "already_recycled": "அது ஏற்கனவே மறுசுழற்சி கோப்புறையில் உள்ளது.",
        "moved": "{name} ஐ ஜார்விஸின் மறுசுழற்சி கோப்புறைக்கு நகர்த்தினேன்.",
        "cant_restore": "அதை மீண்டும் வைக்க முடியவில்லை.",
        "restored": "{name} ஐ மீண்டும் அதன் இடத்தில் வைத்தேன்.",
        "nothing_to_undo": "மாற்றியமைக்க எதுவும் இல்லை.",
        "refused": "மன்னிக்கவும், அதை என்னால் செய்ய முடியாது.",
        "cancelled": "சரி, நான் அதைச் செய்யவில்லை.",
        "at_the_laptop": "அதற்கு லேப்டாப்பில் ஒரு கிளிக் தேவை, அதனால் நான் அதைச் செய்யவில்லை. லேப்டாப் அருகில் மீண்டும் கேளுங்கள்.",
        "stopped": "நிறுத்தினேன்.",
        "failed": "மன்னிக்கவும், அது வேலை செய்யவில்லை.",
        "unconfirmed": "முயற்சித்தேன், ஆனால் அது நடந்ததா என்று உறுதிப்படுத்த முடியவில்லை.",
        "news_none": "இப்போது செய்திகளைப் பெற முடியவில்லை. இணைய இணைப்பைச் சரிபாருங்கள்.",
        "map_opened": "செய்தி வரைபடத்தைத் திறந்தேன்: {countries} நாடுகளில் {n} செய்திகள்.",
        "weather_none": "இப்போது வானிலையைப் பெற முடியவில்லை. இணைய இணைப்பைச் சரிபாருங்கள்.",
        "weather_map": "வானிலை வரைபடத்தைத் திறந்தேன்: {n} இடங்கள்.",
        "board_shown": "பலகையில் காட்டினேன்.",
        "matlab_ran": "குறியீட்டை இயக்கினேன், முடிவுகள் பலகையில் உள்ளன.",
        "matlab_failed": "குறியீடு சரியாக இயங்கவில்லை, பிழை பலகையில் உள்ளது.",
        "mcp_done": "{server} மூலம் அதைச் செய்தேன்.",
        "mcp_failed": "{server} ஆல் அதைச் செய்ய முடியவில்லை.",
        "map_focus": "வரைபடத்தில் {place} காட்டுகிறேன்.",
        "map_zoom_in": "பெரிதாக்கினேன்.",
        "map_zoom_out": "சிறிதாக்கினேன்.",
        "map_close": "வரைபடத்தை மூடினேன்.",
        "map_layer": "வரைபடத்தில் {layer} காட்டுகிறேன்.",
        "map_layer_unavailable": "இந்த வரைபடத்தில் வானிலை அடுக்கை மாற்ற முடியவில்லை. அடுக்கு பொத்தான்களுடன் வானிலை வரைபடத்தைத் திறக்கச் சொல்லுங்கள்.",
        "map_which_layer": "எந்த அடுக்கு? வெப்பநிலை, மேகங்கள், மழை, காற்று, ஈரப்பதம், காற்றழுத்தம், "
                           "செயற்கைக்கோள் படம், அல்லது மழை ரேடார்?",
        "map_which_place": "எந்த இடத்தைக் காட்ட வேண்டும்?",
        "map_not_found": "வரைபடத்தில் காட்ட {place} கிடைக்கவில்லை.",
        "map_not_open": "என் சாளரத்தில் வரைபடம் திறக்கப்படவில்லை. முதலில் செய்தி வரைபடம் அல்லது வானிலை வரைபடத்தைக் கேளுங்கள்.",
    },
}


# The weather map's layers, as they're said (the English is the tools' own: tools/info.py).
LAYER_NAMES: dict[str, dict[str, str]] = {
    "en": {"temperature": "temperature", "clouds": "clouds", "rain": "rain", "wind": "wind",
           "humidity": "humidity", "pressure": "air pressure", "satellite": "satellite picture",
           "radar": "rain radar"},
    "si": {"temperature": "උෂ්ණත්වය", "clouds": "වලාකුළු", "rain": "වැස්ස", "wind": "සුළඟ",
           "humidity": "ආර්ද්‍රතාවය", "pressure": "වායු පීඩනය", "satellite": "චන්ද්‍රිකා ඡායාරූපය",
           "radar": "වැසි රේඩාර් එක"},
    "ta": {"temperature": "வெப்பநிலை", "clouds": "மேகங்கள்", "rain": "மழை", "wind": "காற்று",
           "humidity": "ஈரப்பதம்", "pressure": "காற்றழுத்தம்", "satellite": "செயற்கைக்கோள் படம்",
           "radar": "மழை ரேடார்"},
}


def layer_name(layer: str, lang: str) -> str:
    return LAYER_NAMES.get(lang, LAYER_NAMES["en"]).get(layer) or LAYER_NAMES["en"].get(layer, layer)


def words_for(outcome: Any, lang: str) -> str:
    """What to say about a gate Outcome in `lang` (English: the tool's own words)."""
    table = PHRASES.get(lang)
    if not table:
        return outcome.text
    said = outcome.result.data.get("say") if outcome.result is not None else None
    if outcome.status in ("done", "claimed") or (outcome.status == "failed" and said):
        key, values = said or (None, {})
    elif outcome.status == "unconfirmed":
        key, values = "unconfirmed", {}
    elif outcome.status == "cancelled":
        key = ("at_the_laptop" if "remote" in outcome.reasons
               else "stopped" if outcome.text == "Stopped." else "cancelled")
        values = {}
    elif outcome.status == "refused":
        key, values = ("nothing_to_undo" if "nothing to undo" in outcome.reasons else "refused"), {}
    else:
        key, values = "failed", {}
    phrase = table.get(key or "")
    if values.get("layer"):
        values = {**values, "layer": layer_name(str(values["layer"]), lang)}
    try:
        return phrase.format(**values) if phrase else outcome.text
    except (KeyError, IndexError):
        return outcome.text
