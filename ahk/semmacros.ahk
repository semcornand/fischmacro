;====================================================================================================
;   semmacro's by sem  -  AutoHotkey v2 edition
;   A Roblox Fisch fishing macro: the Python semmacro's rewritten in AutoHotkey.
;
;   Based on DeepFish BETA by Yato (https://www.youtube.com/@Yato) - the original AHK macro.
;   Precision control adapted from IRUS IDIOTPROOF / IRUS COMET by AsphaltCake.
;
;   Settings are shared with the Python version: %APPDATA%\semmacros (Settings.ini, Profiles\*.ini).
;   Updates come from github.com/semcornand/fischmacro (release/semmacros.ahk).
;====================================================================================================
#Requires AutoHotkey v2.0
#SingleInstance Force
#Warn All, Off
Persistent
SetWorkingDir A_ScriptDir
CoordMode "Mouse", "Screen"
CoordMode "Pixel", "Screen"
SendMode "Input"
SetKeyDelay -1, 20
SetMouseDelay -1
ProcessSetPriority "High"
DllCall("SetThreadDpiAwarenessContext", "Ptr", -4, "Ptr")  ; per-monitor DPI aware: real pixels

global APP := "semmacro's"
global VERSION := "1.1.0"          ; AHK edition version (the Python one counts separately)
global TARGET := "ahk_exe RobloxPlayerBeta.exe"   ; --target "<window>" to point it elsewhere (testing)
for i, a in A_Args
    if (a = "--target" && i < A_Args.Length)
        TARGET := A_Args[i + 1]
global REPO_RAW := "https://raw.githubusercontent.com/semcornand/fischmacro/main/release/"

;----------------------------------------------------------------------------------------------- paths
global DATA := EnvGet("APPDATA") "\semmacros"
DirCreate DATA
DirCreate DATA "\Profiles"
global SETTINGS := DATA "\Settings.ini"
if !FileExist(SETTINGS) {
    IniWrite "Default", SETTINGS, "Profiles", "ActiveProfile"
    IniWrite "F1", SETTINGS, "Hotkeys", "StartStop"
    IniWrite "F2", SETTINGS, "Hotkeys", "Reload"
    IniWrite "F3", SETTINGS, "Hotkeys", "Exit"
}
global PROFILE := DATA "\Profiles\" IniRead(SETTINGS, "Profiles", "ActiveProfile", "Default") ".ini"

;--------------------------------------------------------------------------------------------- settings
; [section, key, default, label, kind]   kind: num, text, color, bool, choice:a|b
global FIELDS := [
    ["General", "RestartDelay", "1000", "Wait after a catch (ms)", "num"],
    ["General", "HoldRodCastDuration", "1000", "Cast hold (ms)", "num"],
    ["General", "WaitForBobberDelay", "1000", "Wait for the bobber (ms)", "num"],
    ["General", "NavigationKey", "\", "UI navigation key", "text"],
    ["General", "AutoLowerGraphics", "true", "Lower graphics at start", "bool"],
    ["General", "AutoZoomInCamera", "true", "Zoom the camera in at start", "bool"],
    ["General", "AutoEnableCameraMode", "true", "Camera mode keys at start", "bool"],
    ["Shake", "NavigationShakeFailsafe", "30", "Give up shaking after (s)", "num"],
    ["Shake", "NavigationSpamDelay", "10", "Enter spam every (ms)", "num"],
    ["Shake", "FishBarColorTolerance", "3", "Fish colour tolerance", "num"],
    ["Minigame", "FishColor", "0x434B5B", "Fish colour(s)", "color"],
    ["Minigame", "BarLeftColor", "0xF1F1F1", "Bar colour (left)", "color"],
    ["Minigame", "BarRightColor", "0xF1F1F1", "Bar colour (right)", "color"],
    ["Minigame", "BarColorTolerance", "3", "Bar colour tolerance", "num"],
    ["Minigame", "MinClickMs", "17", "Shortest click (ms)", "num"],
    ["Minigame", "RemembranceMode", "Living", "Remembrance mode (Living/Departed)", "text"],
    ["Minigame", "SpecialRod", "None", "", "hidden"],
    ["Minigame", "RodName", "Flimsy Rod", "", "hidden"],
    ["Tuning", "Kp", "0.5", "Kp", "num"],
    ["Tuning", "Kd", "0.3", "Kd", "num"],
    ["Tuning", "StoppingDistanceMultiplier", "3.0", "Stopping distance x", "num"],
    ["Detection", "ColorSlack", "6", "Extra colour slack", "num"],
    ["Update", "AutoCheck", "1", "Check for updates", "bool01"],
    ["Update", "AutoInstall", "1", "Install updates by itself", "bool01"],
]
global CFG := Map()
LoadSettings() {
    global CFG
    for f in FIELDS {
        file := (f[1] = "Update") ? SETTINGS : PROFILE
        CFG[f[2]] := IniRead(file, f[1], f[2], f[3])
    }
}
SaveSettings() {
    for f in FIELDS {
        file := (f[1] = "Update") ? SETTINGS : PROFILE
        IniWrite CFG[f[2]], file, f[1], f[2]
    }
}
HasArg(name) {
    for a in A_Args
        if (a = name)
            return true
    return false
}
Num(k) => (CFG.Has(k) && IsNumber(CFG[k])) ? CFG[k] + 0 : 0
Flag(k) => (CFG.Has(k) && (CFG[k] = "true" || CFG[k] = "1"))
LoadSettings()

;------------------------------------------------------------------------------------------------- log
global LogLines := []
Log(msg) {
    global LogLines
    LogLines.Push(FormatTime(, "HH:mm:ss") "  " msg)
    try FileAppend FormatTime(, "yyyy-MM-dd HH:mm:ss") "  " msg "`n", DATA "\ahk_log.txt", "UTF-8"
    if LogLines.Length > 300
        LogLines.RemoveAt(1)
    try {
        LogBox.Value := ""
        txt := ""
        for l in LogLines
            txt .= l "`r`n"
        LogBox.Value := txt
        SendMessage 0x115, 7, 0, LogBox   ; scroll to the end
    }
}
Status(msg) {
    try StatusText.Value := msg
}

;--------------------------------------------------------------------------------------- screen capture
; A screen strip into a DIB with one BitBlt (much faster than PixelGetColor per pixel).
class Strip {
    static w := 0, h := 0, bits := 0, hdc := 0, hbm := 0, obm := 0
    static Grab(x, y, w, h) {
        if (w != Strip.w || h != Strip.h) {
            Strip.Free()
            bi := Buffer(40, 0)
            NumPut("UInt", 40, bi, 0), NumPut("Int", w, bi, 4), NumPut("Int", -h, bi, 8)
            NumPut("UShort", 1, bi, 12), NumPut("UShort", 32, bi, 14)
            sdc := DllCall("GetDC", "Ptr", 0, "Ptr")
            Strip.hdc := DllCall("CreateCompatibleDC", "Ptr", sdc, "Ptr")
            pbits := 0
            Strip.hbm := DllCall("CreateDIBSection", "Ptr", sdc, "Ptr", bi, "UInt", 0, "Ptr*", &pbits, "Ptr", 0, "UInt", 0, "Ptr")
            Strip.bits := pbits
            Strip.obm := DllCall("SelectObject", "Ptr", Strip.hdc, "Ptr", Strip.hbm, "Ptr")
            DllCall("ReleaseDC", "Ptr", 0, "Ptr", sdc)
            Strip.w := w, Strip.h := h
        }
        sdc := DllCall("GetDC", "Ptr", 0, "Ptr")
        DllCall("BitBlt", "Ptr", Strip.hdc, "Int", 0, "Int", 0, "Int", w, "Int", h, "Ptr", sdc, "Int", x, "Int", y, "UInt", 0x00CC0020)
        DllCall("ReleaseDC", "Ptr", 0, "Ptr", sdc)
    }
    static Px(x, y) => NumGet(Strip.bits, (y * Strip.w + x) * 4, "UInt") & 0xFFFFFF
    static Free() {
        if Strip.hdc {
            DllCall("SelectObject", "Ptr", Strip.hdc, "Ptr", Strip.obm)
            DllCall("DeleteObject", "Ptr", Strip.hbm)
            DllCall("DeleteDC", "Ptr", Strip.hdc)
        }
        Strip.hdc := 0, Strip.w := 0, Strip.h := 0
    }
}

ColorList(s) {
    out := []
    for part in StrSplit(s, ",", " `t") {
        part := Trim(part)
        if RegExMatch(part, "i)^(0x)?[0-9a-f]{6}$")
            out.Push(Integer((SubStr(part, 1, 2) = "0x") ? part : "0x" part))
    }
    return out
}
Near(c, list, tol) {
    r := (c >> 16) & 255, g := (c >> 8) & 255, b := c & 255
    for t in list {
        if Abs(r - ((t >> 16) & 255)) <= tol && Abs(g - ((t >> 8) & 255)) <= tol && Abs(b - (t & 255)) <= tol
            return true
    }
    return false
}

;---------------------------------------------------------------------------------------------- window
global RX := 0, RY := 0, RW := 0, RH := 0
FindRoblox() {
    global RX, RY, RW, RH
    if !WinExist(TARGET)
        return 0
    hwnd := WinExist(TARGET)
    WinGetClientPos &RX, &RY, &RW, &RH, hwnd
    return hwnd
}

;------------------------------------------------------------------------------------- minigame reading
; The strip where the catching bar sits (same place as DeepFish / the Python version).
global GEO := {L: 0, W: 0, T: 0, H: 0}
Geometry() {
    global GEO
    left := RW / 3.3160, right := RW / 1.4317
    GEO.T := Round(RH / 1.1871), GEO.H := Max(6, Round(RH / 1.1512) - Round(RH / 1.1871))
    GEO.L := Round(left), GEO.W := Round(right - left)
}

; One look at the minigame -> {bar: true/false, bl, bw, fish (strip x or -1)}
Read() {
    Strip.Grab(RX + GEO.L, RY + GEO.T, GEO.W, GEO.H)
    rows := [Round(GEO.H * 0.3), Round(GEO.H * 0.5), Round(GEO.H * 0.7)]
    barCols := ColorList(CFG["BarLeftColor"] "," CFG["BarRightColor"])
    fishCols := ColorList(CFG["FishColor"])
    slack := Num("ColorSlack")
    btol := Num("BarColorTolerance") + slack
    ftol := Num("FishBarColorTolerance") + slack
    W := GEO.W
    ; --- bar: the longest run of bar-coloured columns (2 of 3 rows), small gaps bridged
    best := 0, bestL := -1, runL := -1, last := -10, fx := -1, fbest := 0
    fRunL := -1, fLast := -10
    x := 0
    while x < W {
        nb := 0, nf := 0
        for y in rows {
            c := Strip.Px(x, y)
            if Near(c, barCols, btol)
                nb++
            else if Near(c, fishCols, ftol)
                nf++
        }
        ; the fish line sitting on the bar mustn't split it in two
        if nb >= 2 || (nf >= 2 && x - last <= 4) {
            if (x - last > 4)
                runL := x
            last := x
            if (last - runL + 1 > best)
                best := last - runL + 1, bestL := runL
        }
        if nf >= 2 {
            if (x - fLast > 2)
                fRunL := x
            fLast := x
            fw := fLast - fRunL + 1
            if (fw > fbest && fw <= W * 0.04)
                fbest := fw, fx := fRunL + fw / 2
        }
        x++
    }
    maxFrac := (CFG["BarLeftColor"] = "0xF1F1F1") ? 0.75 : 1.0
    bar := (best >= W * 0.04 && best <= W * maxFrac)
    return {bar: bar, bl: bestL, bw: best, fish: fx}
}

global ROD_NAMES := StrSplit("Abaia's Spite|Abyssal Specter Rod|Acidgrinder|Adventurer's Rod|Anchor n' Chain|Ancient Idol Rod|Antler Rod|Apollo's Sunshot|Arctic Rod|Artisan Rod|Astraeus Serenade|Astral Rod|Astralhook Rod|Auric Rod|Aurora Rod|Avalanche Rod|Axe of Rhoads|Azure Of Lagoon|Bat Whisperer Rod|Beach Ball Rod|Bellona's Waraxe|Birthday Candle Rod|Black Fairy|Blade Of Glorp|Blazebringer Rod|Bloomspire|Bloomspire: Blooming Splendor|Bloomspire: Slumbering Elegance|Bloomspire: Twisted Toxins|Boglin Branch|Bone Blade|Boreal Rod|Breeze Caster|Brick Built Rod|Brick Rod|Brine-Infused Rod|Brother's Rod|Buddy Bond Rod|Bunnybloom Caster|Candy Cane Rod|Candy Cane-Clobber|Carbon Rod|Carrot Rod|Castbound|Celestial Rod|Cerebra|Cerulean Fang Rod|Challenger's Rod|Champions Rod|Chasm-Stalker|Cheeto Rod|Christmas Tree Rod|Chrysalis|Cinder Block Rod|Cinderstring|Clickbait Caster|Clover Rod|Cookie Caster|Coral Rod|Cornucopia Rod|Creamsicle Rod|Crew Rod|Crimsonwrath|Crowbar|Cryolash|Crystalized Rod|Cupid's Bow|Cupid's Embrace|Cusk Purger|D.R.E.D.|Darkheart|Dave Rod|Daybreaker Rod|Dead Man's Rod|Decayed Rod|Demon-Slayer|Depthseeker Rod|Destiny Rod|Doomsekkar Rod|Dreambreaker|Dusekkar Rod|Duskwire|Dutchman's Rod|Eardrum|Egg Rod|Eidolon Rod|Elder Mossripper|Eldritch Rod|Electric Guitar|Ethereal Prism Rod|Event Horizon Rod|Evil Pitchfork|Experimental Rod|Fabulous Rod|Fallen Divinity|Fallen Rod|Fallen Snowblade|Fang of the Eclipse|Fangsplitter|Fast Rod|Firefly Rod|Firework Rod|Fischer's Rod|Fischmas Rod|Fish Photographer|Fixer's Rod|Flimsy Rod|Floatie Rod|Fortune Rod|Free Spirit Rod|Friendly Rod|Frog Rod|Frost Warden Rod|Frostbane Rod|Frostfire Rod|Fruitline|Fungal Rod|Gardenkeeper Rod|Gemstone Rod|Gift Rod|Gingerbread Rod|Great Dreamer Rod|Great Rod of Oscar|Hades' Soul-Scythe|Halibut Harpoon|Hammyshork|Haunted Rod|Heaven's Rod|Ice Warpers Rod|Igneous Rupturer|Jack-o-Blazer|Jinglestar Rod|Katana Rod|Kings Rod|Kraken Rod|Krampus's Rod|Krampus-Kutter|Lemonade Serenade|Leprechaun Line|Leviathan's Fang Rod|Liberty-Line|Lobster Rod|Long Rod|Lucid Rod|Lucky Rod|Lullaby|Luminescent Oath|Luminous Rod|Maelstrom|Magma Rod|Magnet Rod|Marrow Rod|Masterline Rod|Merchant Rod|Merlin's Staff|Meteoric Rod|Microphone Rod|Midas Rod|MiguRod|Milk Rod|Mission Specialist's Rod|Moonlit Rod|Mythical Rod|Nates Blade|Necrotic Rod|Nevermoor|New Years Rod|Nico's Yarncaster|NilCaster|No-Life Rod|Noctone|Nocturnal Rod|Noiseform|North Pole|North-Star Rod|Northstar Line|Nutcracker Caster|Olympian Godbreaker|Omniscient Spinecaster|Onirifalx|Oppressor|Original No-Life Rod|Paintbrush|Paleontologist's Rod|Paper Fan Rod|Part|Patriot Rod|Pen Rod|Peppermint Rod|Phoenix Rod|Pinion's Aria|Plaguereaver|Plastic Rod|Polaris Serenade|Pool Noodle Rod|Popsicle Rod|Poseidon Rod|Poseidon's Lance|Precision Rod|Rainbow Cluster Rod|Random Rod|Rapid Rod|Record Breaker|Reinforced Rod|Relic Rod|Remembrance|Requiem|Resourceful Rod|Riptide Rod|Rod of the Cosmos|Rod Of The Depths|Rod Of The Eternal King|Rod Of The Exalted One|Rod Of The Forgotten Fang|Rod of the Singularity|Rod Of The Zenith|Rod Of Time|Rose Rend|Rose Rod|Ruinous Oath|Sand Castle Caster|Sanguine Spire|Santa's Miracle Rod|Santa's Wishkeeper|Scalding Hook|Scarlet Ravager|Scarlet Spincaster Rod|Scavenger Rod|Scurvy Rod|Seasons Rod|Seraphic Rod|Shady Rod|Shamrock Rod|Silly Fun Happy Rod|Smurf Rod|Snowman Rod|SOULREAPER|Soulseamed Felina|Sovereign Doombringer|Spirit of the Forest|Spiritbinder|Splitbranch Twig|Spooky Rod|Starshell Rod|Steady Rod|Steampunk Rod|Stellarwave Melody|Stone Hammer|Stone Rod|Summit Rod|Sunken Rod|Superstar Rod|Sweet-Stinger|Sword of Darkness|Sword of Light|Tempest Rod|Terrotrapper|Test Rod|Thalassar's Ruin|The Boom Ball|The Lost Rod|Tidal Wave Rod|Tidemourner|Tiki Rod|Titanium Rod|Toxic Spire Rod|Toxinburst Rod|Training Rod|Tranquility Rod|Treasure Rod|Trident Rod|Tryhard Rod|Turkey-Leg Line|Upside-Down Rod|Verdant Oath|Verdant Shear Rod|View Smasher|Vinefang Rod|Vineweaver Rod|Volcanic Rod|Voyager Rod|Webweaver Rod|Wicked Fang Rod|Wildflower Rod|Wind Elemental|Wingkeeper|Wingripper|Wisdom Rod|Xorcist|Zeus Rod|Zeus's Thundermaul", "|")
global ROD_SPECIAL := Map("Pinion's Aria", "Pinions Aria", "Requiem", "Requiem", "Darkheart", "Darkheart", "Bellona's Waraxe", "Bellona's Waraxe", "Dreambreaker", "Dreambreaker", "Tranquility Rod", "Tranquility", "Noiseform", "Noiseform", "Verdant Oath", "Verdant Oath", "Lullaby", "Lullaby", "Castbound", "Castbound", "Remembrance", "Remembrance", "MiguRod", "MiguRod", "Halibut Harpoon", "Halibut Harpoon", "Splitbranch Twig", "Splitbranch Twig", "Tryhard Rod", "Tryhard Rod", "Stellarwave Melody", "Stellarwave Melody", "Black Fairy", "Black Fairy", "Record Breaker", "Recordbreaker", "Duskwire", "Duskwire", "Milk Rod", "Milk Rod")
global ROD_PRESETS := Map("Nates Blade", Map("BarLeftColor", "0xAD1124,0xA31827,0xB11022", "BarRightColor", "0xAD1124,0xA31827,0xB11022", "BarColorTolerance", "12", "FishColor", "0xF6C03C,0xF8E443,0xF0D040", "FishBarColorTolerance", "20"), "Onirifalx", Map("BarLeftColor", "0xBFE7FC", "BarRightColor", "0x6887AF", "BarColorTolerance", "12", "FishColor", "0x000000", "FishBarColorTolerance", "8"), "Astraeus Serenade", Map("FishColor", "0x98816E", "FishBarColorTolerance", "20", "BarLeftColor", "0xD8C55B", "BarRightColor", "0x9E59FF", "BarColorTolerance", "10"), "Verdant Oath", Map("FishColor", "0x434B5B", "BarLeftColor", "0x67512C", "BarRightColor", "0x65502D", "ArrowColor", "0x848587", "BarColorTolerance", "3", "FishBarColorTolerance", "12", "ArrowColorTolerance", "0"), "Halibut Harpoon", Map("FishColor", "0x0D0B0B", "BarLeftColor", "0x5D52A8", "BarRightColor", "0x5D52A8", "ArrowColor", "0x413A76", "BarColorTolerance", "3", "FishBarColorTolerance", "3", "ArrowColorTolerance", "3"), "Remembrance", Map("FishColor", "0xFFFFFF", "FishBarColorTolerance", "10", "BarLeftColor", "0xB5B5B5", "BarRightColor", "0xB5B5B5", "BarColorTolerance", "10"), "MiguRod", Map("BarLeftColor", "0xE9B681,0xE0A66F,0xD1935B", "BarRightColor", "0xE9B681,0xE0A66F,0xD1935B", "BarColorTolerance", "14", "FishColor", "0xF9D9D4,0xFAD6CE,0xF9D4C7,0xF9D2C4,0xF8D0B7", "FishBarColorTolerance", "10"), "Record Breaker", Map("BarLeftColor", "0x9E3030,0xDF6E6E,0xDC4A4A,0x661212,0x571A1A,0x7A3C3C,0x792929,0x380A0A", "BarRightColor", "0x9E3030,0xDF6E6E,0xDC4A4A,0x661212,0x571A1A,0x7A3C3C,0x792929,0x380A0A", "BarColorTolerance", "14", "FishColor", "0x434B5B", "FishBarColorTolerance", "6", "ArrowColor", "0xFF00FF", "ArrowColorTolerance", "0"))
global ROD_STANDARD := Map("FishColor", "0x434B5B", "BarLeftColor", "0xF1F1F1", "BarRightColor", "0xF1F1F1", "ArrowColor", "0x848587", "BarColorTolerance", "3", "FishBarColorTolerance", "3", "ArrowColorTolerance", "3")

;---------------------------------------------------------------------------------------- special rods
; Rods with their own minigame look. Each returns {bar, bl, bw, fish} like Read(), all in strip x.
global AHK_SPECIAL := Map("Castbound", 1, "Milk Rod", 1, "MiguRod", 1, "Remembrance", 1, "Verdant Oath", 1
    , "Duskwire", 1, "Dreambreaker", 1)

ReadAny() {
    rod := CFG["SpecialRod"]
    switch rod {
        case "Castbound": return ReadCastbound()
        case "Milk Rod": return ReadMilk()
        case "MiguRod": return ReadMigu()
        case "Remembrance": return ReadRemembrance()
        case "Verdant Oath": return ReadVerdant()
        case "Duskwire": return ReadDuskwire()
    }
    return Read()
}

RGB(c, &r, &g, &b) {
    r := (c >> 16) & 255, g := (c >> 8) & 255, b := c & 255
}
Lum(x, y) {
    c := Strip.Px(x, y)
    return (((c >> 16) & 255) + ((c >> 8) & 255) + (c & 255)) / 3
}
; longest run of true columns in arr (1-based array of 0/1), bridging gaps of up to `gap`
; -> [start, last] (0-based strip x) or 0
LongestRun(arr, gap) {
    best := 0, bs := -1, be := -1, runL := -1, last := -1000
    for i, on in arr {
        x := i - 1
        if !on
            continue
        if (x - last > gap + 1)
            runL := x
        last := x
        if (last - runL > best || bs < 0)
            best := last - runL, bs := runL, be := last
    }
    return bs < 0 ? 0 : [bs, be]
}
; all runs [start, last] of true columns, bridging up to `gap` missing columns
Runs(arr, gap) {
    out := [], runL := -1, last := -1000
    for i, on in arr {
        x := i - 1
        if !on
            continue
        if (x - last > gap + 1) {
            if runL >= 0
                out.Push([runL, last])
            runL := x
        }
        last := x
    }
    if runL >= 0
        out.Push([runL, last])
    return out
}
GrabRod() {
    Strip.Grab(RX + GEO.L, RY + GEO.T, GEO.W, GEO.H + 20)
}

; Castbound (port of DeepFish's CastboundScan): rainbow bar on a purple track, violet sword = fish.
; A dark block crossing the bar doesn't split it; the burning (darker, redder) sword still counts.
ReadCastbound() {
    GrabRod()
    H := GEO.H, W := GEO.W, mid := H // 2
    tn := 0, tmin := W, tmax := -1
    loop W {
        x := A_Index - 1
        RGB(Strip.Px(x, mid), &r, &g, &b)
        s := r + g + b
        if (b - g > 20 && r - g > 5 && s >= 180 && s <= 340)
            tn++, tmin := Min(tmin, x), tmax := Max(tmax, x)
    }
    if (tn < W * 0.10 || tmax - tmin + 1 < W * 0.45)
        return {bar: false, bl: -1, bw: 0, fish: -1}
    rows := [H // 3, H // 2, (H * 2) // 3], srows := [H // 6, H // 2, (H * 5) // 6]
    hit := [], dark := [], sword := []
    loop W {
        x := A_Index - 1, nh := 0, nd := 0, ns := 0
        for y in rows {
            RGB(Strip.Px(x, y), &r, &g, &b)
            s := r + g + b
            trk := (b - g > 20 && r - g > 5 && s >= 180 && s <= 340)
            sw := (g < 90 && b > 130 && b - g > 80 && r < 160) || (g < 45 && b > 60 && b - g > 40 && r - g > 30 && r < 140)
            if (!trk && !sw && s >= 110)
                nh++
            if (s < 110)
                nd++
        }
        for y in srows {
            RGB(Strip.Px(x, y), &r, &g, &b)
            if (g < 90 && b > 130 && b - g > 80 && r < 160) || (g < 45 && b > 60 && b - g > 40 && r - g > 30 && r < 140)
                ns++
        }
        hit.Push(nh >= 2), dark.Push(nd >= 2), sword.Push(ns >= 2)
    }
    gapMax := Max(30, Round(W * 0.035))
    both := []
    for i, hv in hit
        both.Push(hv || dark[i])
    bl := -1, bw := 0
    for run in Runs(both, gapMax) {
        a := -1, e := -1
        x := run[1]
        while x <= run[2] {
            if hit[x + 1] {
                if a < 0
                    a := x
                e := x
            }
            x++
        }
        if (a >= 0 && e - a + 1 > bw)
            bl := a, bw := e - a + 1
    }
    if !(bw >= 24 && bw <= W * 0.85)
        bl := -1, bw := 0
    fish := -1, fb := 0
    for run in Runs(sword, 6)
        if (run[2] - run[1] + 1 >= 6 && run[2] - run[1] > fb)
            fb := run[2] - run[1], fish := (run[1] + run[2]) // 2
    return {bar: bw > 0, bl: bl, bw: bw, fish: fish}
}

; Milk Rod (measured from a real recording): white spoon bar on a purple track with white text.
; Under the track only the spoon's bowl (51/761 of the track wide, 40/761 from the spoon's left
; end) and the fish line's stub stick out.
global MilkPrevBowl := -1
ReadMilk() {
    global MilkPrevBowl
    GrabRod()
    H := GEO.H, W := GEO.W
    pur := 0, tot := 0
    y := 0
    while y < H {
        x := 0
        while x < W {
            RGB(Strip.Px(x, y), &r, &g, &b)
            pur += (b > 120 && g < 90 && r > 70), tot++
            x += 3
        }
        y += 3
    }
    if (pur < tot * 0.15)
        return {bar: false, bl: -1, bw: 0, fish: -1}
    r0 := H + Max(1, Round(H * 0.07)), r1 := Min(H + 19, H + Max(4, Round(H * 0.48)))
    light := []
    loop W {
        x := A_Index - 1, n := 0
        y := r0
        while y < r1 {
            RGB(Strip.Px(x, y), &r, &g, &b)
            n += (Min(r, g, b) > 170)
            y++
        }
        light.Push(n * 2 > (r1 - r0))
    }
    k := W / 761.0, bowlW := 51 / 761 * W
    bowls := [], fishes := []
    for run in Runs(light, 2) {
        rw := run[2] - run[1] + 1
        if (rw >= 0.75 * bowlW && rw <= 1.15 * bowlW)
            bowls.Push(run[1])
        else if (rw >= 3 * k && rw <= 15 * k)
            fishes.Push((run[1] + run[2]) / 2)
        else if (rw > 1.15 * bowlW && rw <= bowlW + 18 * k) {
            rightBowl := run[2] - bowlW
            if (MilkPrevBowl >= 0 && Abs(rightBowl - MilkPrevBowl) < Abs(run[1] - MilkPrevBowl))
                bowls.Push(rightBowl), fishes.Push(run[1] + 3 * k)
            else
                bowls.Push(run[1]), fishes.Push(run[2] - 3 * k)
        }
    }
    if !bowls.Length
        return {bar: false, bl: -1, bw: 0, fish: -1}
    a := bowls[1]
    if (MilkPrevBowl >= 0)
        for bb in bowls
            if Abs(bb - MilkPrevBowl) < Abs(a - MilkPrevBowl)
                a := bb
    MilkPrevBowl := a
    bl := a - 40 / 761 * W, bw := 462 / 761 * W
    fish := -1
    for f in fishes
        if (fish < 0 || Abs(f - (bl + bw / 2)) < Abs(fish - (bl + bw / 2)))
            fish := f
    return {bar: true, bl: bl, bw: bw, fish: fish}
}

; MiguRod (DeepFish's MiguBarScan/MiguScan): peach bar on a red track; the fish line uses the fish colours.
ReadMigu() {
    GrabRod()
    H := GEO.H, W := GEO.W
    rows := [Round(H * 0.3), Round(H * 0.5), Round(H * 0.7)]
    trk := 0, hits := []
    loop W {
        x := A_Index - 1, n := 0
        for i, y in rows {
            RGB(Strip.Px(x, y), &r, &g, &b)
            if (i = 2 && r > 150 && g < 110 && r - g > 90 && r - b > 55)
                trk++
            n += (r > 190 && g >= 140 && g <= 245 && b >= 90 && b <= 215 && r - b > 40)
        }
        hits.Push(n >= 2)
    }
    if (trk < W * 0.25)
        return {bar: false, bl: -1, bw: 0, fish: -1}
    run := LongestRun(hits, Max(12, Round(W * 0.035)))
    bar := run && (run[2] - run[1] + 1 >= Max(24, Round(W * 0.05))) && (run[2] - run[1] + 1 <= W * 0.85)
    return {bar: bar, bl: run ? run[1] : -1, bw: run ? run[2] - run[1] + 1 : 0, fish: NarrowFish(rows)}
}

; the fish line: narrow runs of the fish colour seen in at least 2 rows -> strip x or -1
NarrowFish(rows, maxW := 0) {
    W := GEO.W
    fc := ColorList(CFG["FishColor"]), tol := Max(6, Num("FishBarColorTolerance"))
    maxW := maxW ? maxW : Max(8, Round(W * 0.03))
    on := []
    loop W {
        x := A_Index - 1, n := 0
        for y in rows
            n += Near(Strip.Px(x, y), fc, tol)
        on.Push(n >= 2)
    }
    best := -1
    for run in Runs(on, 0)
        if (run[2] - run[1] + 1 >= 2 && run[2] - run[1] + 1 <= maxW)
            best := (run[1] + run[2]) / 2
    return best
}

; Remembrance (DeepFish's RemBarScan/RemembranceScan/RemAimX): grey bar (light = Living, dark =
; Departed); keep the white fish in the bar and the dark fish out of it.
ReadRemembrance() {
    GrabRod()
    H := GEO.H, W := GEO.W
    dep := (CFG.Has("RemembranceMode") && CFG["RemembranceMode"] = "Departed")
    lo := dep ? 55 : 145, hi := dep ? 110 : 235
    rows := [Round(H * 0.2), Round(H * 0.5), Round(H * 0.8)]
    hits := []
    loop W {
        x := A_Index - 1, n := 0
        for y in rows {
            RGB(Strip.Px(x, y), &r, &g, &b)
            l := (r + g + b) / 3
            n += (Abs(r - g) <= 10 && Abs(g - b) <= 10 && l >= lo && l <= hi)
        }
        hits.Push(n >= 2)
    }
    run := LongestRun(hits, Max(6, Round(W * 0.018)))
    bw := run ? run[2] - run[1] + 1 : 0
    bar := (bw >= W * 0.08 && bw <= W * 0.35)
    white := NarrowFish([Round(H * 0.3), Round(H * 0.5), Round(H * 0.7)])
    if white < 0
        return {bar: bar, bl: run ? run[1] : -1, bw: bw, fish: -1}
    ; the dark fish: a dark notch, much darker than both sides
    off := Max(8, Round(W * 0.02)), mid := H // 2, darkX := -1, bestV := 0
    x := off
    while x < W - off {
        c := Lum(x, mid), ln := Lum(x - off, mid), rn := Lum(x + off, mid)
        m := Max(8, Round(((ln + rn) / 2) * 0.25))
        if (ln - c >= m && rn - c >= m) {
            v := 0
            for y in rows {
                c2 := Lum(x, y), l2 := Lum(x - off, y), r2 := Lum(x + off, y)
                m2 := Max(8, Round(((l2 + r2) / 2) * 0.25))
                v += (l2 - c2 >= m2 && r2 - c2 >= m2)
            }
            if (v >= 2 && v > bestV)
                bestV := v, darkX := x
        }
        x++
    }
    aim := white
    if (bar && darkX >= 0) {
        half := bw / 2, clear := half + (dep ? bw * 0.15 : bw * 0.06)
        if (Abs(darkX - white) <= clear + half) {
            if (darkX > white)
                aim := dep ? darkX - clear : Max(darkX - clear, white - half + 2)
            else
                aim := dep ? darkX + clear : Min(darkX + clear, white + half - 2)
        }
    }
    return {bar: bar, bl: run ? run[1] : -1, bw: bw, fish: aim}
}

; Verdant Oath (DeepFish's VerdantBarScan/VerdantFishX): only the green part of the bar counts,
; with brown wood next to one of its ends.
ReadVerdant() {
    GrabRod()
    H := GEO.H, W := GEO.W
    ls := [], rs := []
    for y in [Round(H * 0.3), Round(H * 0.5), Round(H * 0.7)] {
        a := -1, e := -1
        loop W {
            x := A_Index - 1
            RGB(Strip.Px(x, y), &r, &g, &b)
            if ((r = 0x3B && g = 0x81 && b = 0x13) || (g > 80 && g - r > 22 && g - b > 22)) {
                if a < 0
                    a := x
                e := x
            }
        }
        if (a >= 0 && e - a + 1 >= W * 0.04 && e - a + 1 <= W * 0.85)
            ls.Push(a), rs.Push(e)
    }
    fish := NarrowFish([Round(H * 0.3), Round(H * 0.5), Round(H * 0.7)], Round(W * 0.04))
    if ls.Length < 2
        return {bar: false, bl: -1, bw: 0, fish: fish}
    a := (ls.Length = 3) ? Median3(ls) : Max(ls*), e := (rs.Length = 3) ? Median3(rs) : Min(rs*)
    o := Round(W * 0.005) + 1
    ok := Brown(a - o) || Brown(e + o)
    return {bar: ok && e - a + 1 >= W * 0.04, bl: a, bw: e - a + 1, fish: fish}
}
Median3(a) {
    s := [a[1], a[2], a[3]]
    if s[1] > s[2]
        t := s[1], s[1] := s[2], s[2] := t
    if s[2] > s[3]
        t := s[2], s[2] := s[3], s[3] := t
    if s[1] > s[2]
        t := s[1], s[1] := s[2], s[2] := t
    return s[2]
}
Brown(x) {
    if (x < 0 || x >= GEO.W)
        return false
    sr := 0, sg := 0, sb := 0, n := 0
    y := 0
    while y < GEO.H {
        RGB(Strip.Px(x, y), &r, &g, &b)
        sr += r, sg += g, sb += b, n++
        y += 12
    }
    return n && (sr / n > sg / n + 10) && (sr / n > sb / n + 20)
}

; Duskwire: near-black track, white fish line, the bar is a bright left edge that fades out
; (its right end can't be seen), so its width is a fixed share of the track (77/775).
ReadDuskwire() {
    GrabRod()
    H := GEO.H, W := GEO.W, mid := H // 2
    lums := []
    loop W
        lums.Push(Lum(A_Index - 1, mid))
    ; the track is near black
    srt := lums.Clone()
    n := 0
    for v in srt
        n += (v > 30)
    if (n > W * 0.5)
        return {bar: false, bl: -1, bw: 0, fish: -1}
    fishes := []
    on := []
    for v in lums
        on.Push(v >= 200)
    for run in Runs(on, 2)
        if (run[2] - run[1] + 1 <= Max(4, RW * 0.012))
            fishes.Push((run[1] + run[2]) / 2)
    bw := 77 / 775 * W, best := -1, bestS := -1
    x := 2
    while x < W - 6 {
        nearF := false
        for f in fishes
            if Abs(x - f) <= 8
                nearF := true
        if (!nearF && lums[x + 1] >= 40 && lums[x - 1] <= 15) {
            e := Min(W - 1, x + Round(bw * 0.4))
            if (e - x >= 6 && lums[x + 3] >= 12 && lums[x + 3] > lums[e + 1] + 8 && lums[x + 1] > bestS)
                bestS := lums[x + 1], best := x
        }
        x++
    }
    fish := fishes.Length ? fishes[1] : -1
    if best < 0
        return {bar: false, bl: -1, bw: 0, fish: fish}
    return {bar: true, bl: best, bw: Min(bw, W - best), fish: fish}
}

;------------------------------------------------------------------------------------------ rod picker
SetRodColours(name) {
    preset := ROD_PRESETS.Has(name) ? ROD_PRESETS[name] : ROD_STANDARD
    for k, v in ROD_STANDARD
        if CFG.Has(k)
            CFG[k] := v
    for k, v in preset
        if CFG.Has(k)
            CFG[k] := v
}
ApplyRod(name) {
    SetRodColours(name)
    sp := ROD_SPECIAL.Has(name) ? ROD_SPECIAL[name] : "None"
    CFG["RodName"] := name
    CFG["SpecialRod"] := AHK_SPECIAL.Has(sp) ? sp : "None"
    for f in FIELDS
        if Edits.Has(f[2]) && f[5] != "bool" && f[5] != "bool01"
            Edits[f[2]].Value := CFG[f[2]]
    SaveSettings()
    if (sp != "None" && !AHK_SPECIAL.Has(sp))
        Log(name ": its special minigame isn't in the AHK edition yet - using normal detection (the exe has it).")
    else
        Log("Rod set to " name (sp != "None" ? " (" sp " minigame)" : "") ".")
    try RodInfo.Value := RodText(name)
}
RodText(name) {
    sp := ROD_SPECIAL.Has(name) ? ROD_SPECIAL[name] : "None"
    if (sp = "None")
        return ROD_PRESETS.Has(name) ? "Own colours, normal minigame." : "Normal white bar."
    return AHK_SPECIAL.Has(sp) ? "Special minigame: supported." : "Special minigame: exe only for now."
}

;------------------------------------------------------------------------------------------- trackers
; Alpha-beta tracker: smooth position and speed, and ignore single-frame jumps.
class Track {
    __New() => this.Reset()
    Reset() {
        this.x := 0, this.v := 0, this.t := 0, this.ok := false, this.miss := 0
    }
    Update(x) {
        t := A_TickCount / 1000
        if !this.ok {
            this.x := x, this.v := 0, this.t := t, this.ok := true
            return
        }
        dt := Max(0.001, t - this.t)
        px := this.x + this.v * dt
        r := x - px
        if (Abs(r) > GEO.W * 0.35 && this.miss < 3) {   ; a jump that big is a misread
            this.miss++
            return
        }
        this.miss := 0
        this.x := px + 0.55 * r
        this.v := this.v + 0.25 * r / dt
        this.t := t
    }
    Pos() => this.x + this.v * Min(0.05, A_TickCount / 1000 - this.t)
}

;---------------------------------------------------------------------------------------------- input
global Down := false, DownAt := 0, UpAt := 0
Press(want) {
    global Down, DownAt, UpAt
    if (want = Down)
        return
    last := Down ? DownAt : UpAt
    if (A_TickCount - last < Max(0, Num("MinClickMs")))   ; the game reads the mouse once a frame
        return
    if want {
        Send "{LButton down}"
        Down := true, DownAt := A_TickCount
    } else {
        Send "{LButton up}"
        Down := false, UpAt := A_TickCount
    }
}
ForceUp() {
    global Down, UpAt
    Send "{LButton up}"
    Down := false, UpAt := A_TickCount
}

; Hold for `duty` of the time (0..1), timed in ms rather than loop passes.
global DutyAcc := 0, DutyT := 0
DutyWant(duty) {
    global DutyAcc, DutyT
    t := A_TickCount
    dt := DutyT ? Min(50, t - DutyT) / 1000 : 0
    DutyT := t
    DutyAcc := Min(0.05, Max(-0.05, DutyAcc + (duty - (Down ? 1 : 0)) * dt))
    return Down ? (DutyAcc > 0) : (DutyAcc >= 0)
}

;---------------------------------------------------------------------------------------------- engine
global Running := false, Catches := 0, StartTick := 0, LastCast := 0

Check() {
    if !Running
        throw Error("stopped")
    if !WinActive(TARGET) {
        Log("Roblox isn't the active window - stopped.")
        throw Error("stopped")
    }
}
Wait(ms) {
    end := A_TickCount + ms
    while A_TickCount < end {
        Check()
        Sleep Min(10, end - A_TickCount)
    }
}

Toggle(*) {
    global Running
    if Running {
        Running := false
        return
    }
    SetTimer RunMacro, -1
}

RunMacro() {
    global Running, StartTick
    if Running
        return
    if !FindRoblox() {
        Log("Roblox isn't open.")
        return
    }
    Running := true, StartTick := A_TickCount
    try StartBtn.Text := "■  Stop (" HK("StartStop") ")"
    Log("Started.")
    try {
        WinActivate TARGET
        WinWaitActive TARGET, , 2
        FindRoblox(), Geometry()
        StartUp()
        loop {
            CastRod()
            if Shake()
                Fight()
        }
    } catch Error as e {
        if (e.Message != "stopped")
            Log("Error: " e.Message " (line " e.Line ")")
    }
    ForceUp()
    Running := false
    try StartBtn.Text := "►  Start (" HK("StartStop") ")"
    Status("Idle")
    Log("Stopped.")
}

StartUp() {
    if Flag("AutoLowerGraphics") {
        Status("Lowering graphics")
        Send "{Shift down}"
        loop 20 {
            Send "{F10}"
            Wait(50)
        }
        Send "{Shift up}"
    }
    if Flag("AutoZoomInCamera") {
        Status("Zooming in")
        loop 20 {
            Send "{WheelUp}"
            Wait(50)
        }
        Send "{WheelDown}"
        Wait(250)
    }
    if Flag("AutoEnableCameraMode") {
        Status("Camera mode")
        for k in ["2", "1", CFG["NavigationKey"]] {
            Wait(5)
            Send "{" k "}"
        }
        loop 10 {
            Wait(5)
            Send "{Right}"
        }
        Send "{Enter}"
        Wait(5)
    }
}

CastRod() {
    global LastCast
    Status("Casting")
    ; never two casts within 2 s, and the mouse must be up first (a press right after a release,
    ; or during the catch animation, is ignored and the cast becomes a useless quick click)
    gap := 2000 - (A_TickCount - LastCast)
    if gap > 0
        Wait(gap)
    ForceUp()
    Wait(150)
    LastCast := A_TickCount
    Send "{LButton down}"
    Wait(Max(300, Num("HoldRodCastDuration")))
    Send "{LButton up}"
    Wait(Num("WaitForBobberDelay"))
}

; Spam Enter (UI navigation picks the shake button) until the minigame shows. true = minigame.
Shake() {
    Status("Shaking")
    deadline := A_TickCount + Max(1, Num("NavigationShakeFailsafe")) * 1000
    seen := 0
    while A_TickCount < deadline {
        Check()
        r := ReadAny()
        seen := (r.bar && r.fish >= 0) ? seen + 1 : 0
        if seen >= 3
            return true
        Send "{Enter}"
        Wait(Max(1, Num("NavigationSpamDelay")))
    }
    Log("No minigame within " Num("NavigationShakeFailsafe") " s - casting again.")
    return false
}

Fight() {
    global Catches, DutyAcc, DutyT
    Status("Reeling")
    bt := Track(), ft := Track()
    barW := 0, seenBar := false, t0 := A_TickCount, lastSeen := A_TickCount
    dutyAvg := 0.5, bias := 0.0, prevT := 0
    dbX0 := -1, dbMove := 0, dbInv := false
    DutyAcc := 0, DutyT := 0
    rs := 2560 / Max(1, RW)
    trackL := 0, trackR := GEO.W
    loop {
        Check()
        r := ReadAny()
        now := A_TickCount
        if r.bar {
            seenBar := true, lastSeen := now
            barW := barW ? barW * 0.8 + r.bw * 0.2 : r.bw
            bt.Update(r.bl + r.bw / 2)
            if dbX0 < 0
                dbX0 := r.bl + r.bw / 2
        }
        if r.fish >= 0 {
            ft.Update(r.fish)
            lastSeen := now
        }
        ; -- not a real minigame yet: don't tap the button (that only spams the cast)
        if !seenBar {
            ForceUp()
            if (now - t0 > 2500) {
                Log("False start (no bar) - casting again.")
                return
            }
            continue
        }
        ; -- the minigame is gone: the fish was caught or got away
        if (now - lastSeen > 700) {
            ForceUp()
            Catches++
            try CatchText.Value := "Catches: " Catches
            Log("Fight over.")
            Wait(Num("RestartDelay"))
            return
        }
        if (now - t0 > 180000) {
            Log("Fight took over 3 minutes - casting again.")
            ForceUp()
            return
        }
        if !(r.bar) {
            ; bar not seen this moment but the fish is: keep the usual hold rate
            Press(DutyWant(dutyAvg))
            continue
        }
        dutyAvg := dutyAvg * 0.9 + (Down ? 0.1 : 0)
        ; -- precision control (BarPrecisionControl)
        barX := bt.Pos(), fishX := ft.ok ? ft.Pos() : r.fish
        if fishX < 0
            continue
        posErr := barX - fishX
        relVel := bt.v - ft.v
        stopDist := Abs(relVel) * Num("StoppingDistanceMultiplier")
        halfW := barW / 2
        minReach := trackL + halfW, maxReach := trackR - halfW
        zoneE := Min(36 / rs, barW * 0.35), zoneV := 120 / rs
        dt := prevT ? (now - prevT) / 1000 : 0
        prevT := now
        runL := barX - halfW
        if (fishX < minReach)
            want := false
        else if (fishX > maxReach)
            want := true
        else if (Abs(posErr) <= zoneE && Abs(relVel) <= zoneV) {
            kp := 0.0122 * rs, kd := 0.00488 * rs
            if (dt > 0 && dt < 0.1)
                bias := Min(0.2, Max(-0.2, bias - 0.25 * kp * posErr * dt))
            duty := Min(1.0, Max(0.0, 0.463 + bias - kp * posErr - kd * relVel))
            want := DutyWant(duty)
        } else if (fishX >= runL && fishX <= runL + barW) {
            if (posErr < -stopDist)
                want := true
            else if (posErr > stopDist)
                want := false
            else {
                kpp := Num("Kp"), kdd := Num("Kd")
                look := (kpp > 0) ? kdd / kpp : 0.12
                look := Min(Max(look, 0.02), 1.5)
                want := !(posErr + relVel * look > 0)
            }
        } else
            want := !(Num("Kp") * posErr + Num("Kd") * relVel > 0)
        ; Dreambreaker: the controls flip a moment after the bar starts moving (or ~3 s in)
        if (CFG["SpecialRod"] = "Dreambreaker") {
            if (!dbMove && Abs(barX - dbX0) > Max(6, 12 * RH / 1440))
                dbMove := now
            if (!dbInv && ((dbMove && now - dbMove >= 1400) || now - t0 >= 3100))
                dbInv := true
            if dbInv
                want := !want
        }
        Press(want)
    }
}

;--------------------------------------------------------------------------------------------- updates
UpdateCheck(manual := false) {
    if Running && !manual
        return
    tmp := A_Temp "\semmacros_latest_ahk.json"
    try {
        Download REPO_RAW "latest_ahk.json?t=" A_TickCount, tmp
        txt := FileRead(tmp)
        FileDelete tmp
    } catch {
        if manual
            Log("Update check: couldn't reach GitHub.")
        return
    }
    if !RegExMatch(txt, '"version"\s*:\s*"v?([\d.]+)"', &m) {
        if manual
            Log("Update check: no version info on GitHub.")
        return
    }
    if VerCompare(m[1], VERSION) <= 0 {
        if manual
            Log("You have the newest AHK version (" VERSION ").")
        return
    }
    Log("Update " m[1] " is available.")
    try UpdText.Value := "Update available: " m[1]
    if Flag("AutoInstall") || manual
        UpdateInstall(m[1])
}
UpdateInstall(ver) {
    if Running {
        try UpdText.Value := "Update " ver " installs when you stop the macro"
        SetTimer () => UpdateInstall(ver), -5000
        return
    }
    new := A_ScriptDir "\semmacros_new.ahk"
    try {
        Download REPO_RAW "semmacros.ahk?t=" A_TickCount, new
        body := FileRead(new)
        if !InStr(body, "#Requires AutoHotkey v2") || !InStr(body, 'VERSION := "' ver '"')
            throw Error("the download doesn't look right")
        FileCopy A_ScriptFullPath, A_ScriptDir "\semmacros_old.ahk", 1
        FileMove new, A_ScriptFullPath, 1
    } catch Error as e {
        Log("Update failed: " e.Message)
        try FileDelete new
        return
    }
    Log("Updated to " ver " - restarting.")
    Sleep 300
    Reload
}

;------------------------------------------------------------------------------------------------- GUI
HK(name) => IniRead(SETTINGS, "Hotkeys", name, name = "StartStop" ? "F1" : name = "Reload" ? "F2" : "F3")

; semmacros.ahk --selftest W H : read the minigame from a screen of that size at 0,0 and print it
if (A_Args.Length >= 3 && A_Args[1] = "--selftest") {
    OnError((e, *) => (FileAppend("ERROR: " e.Message " line " e.Line "`n", "*"), ExitApp(2)))
    RX := 0, RY := Integer(A_Args.Length >= 5 ? A_Args[5] : 0), RW := Integer(A_Args[2]), RH := Integer(A_Args[3])
    if A_Args.Length >= 4 {
        CFG["SpecialRod"] := A_Args[4]
        SetRodColours(A_Args[4])
    }
    Geometry()
    t := A_TickCount
    loop 5
        r := ReadAny()
    FileAppend Format("bar={} bl={} bw={} fish={} strip L={} T={} W={} H={} ms/read={}`n", r.bar, r.bl, r.bw
        , r.fish, GEO.L, GEO.T, GEO.W, GEO.H, (A_TickCount - t) / 5), "*"
    ExitApp
}

global MainGui := Gui("+MinSize560x420", APP "  (AHK " VERSION ")")
MainGui.BackColor := "1E2228"
MainGui.SetFont("s10 cE6E6E6", "Segoe UI")
MainGui.SetFont("s16 bold")
MainGui.AddText("x14 y10", APP " by sem")
MainGui.SetFont("s9 norm c8A93A0")
MainGui.AddText("x14 y+2", "AutoHotkey edition · Based on DeepFish BETA by Yato · Precision control adapted from IRUS by AsphaltCake")
MainGui.SetFont("s10 bold cFF6B5B")
MainGui.AddText("x14 y+8", "IMPORTANT: turn OFF screen shake in Fisch:  Settings → Appearance → Accessibility.")
MainGui.SetFont("s10 bold cFFD34D")
global UpdText := MainGui.AddText("x14 y+4 w520", "")
MainGui.SetFont("s10 norm cE6E6E6")
global StartBtn := MainGui.AddButton("x14 y+6 w160 h34", "►  Start (" HK("StartStop") ")")
StartBtn.OnEvent("Click", Toggle)
global StatusText := MainGui.AddText("x+14 yp+8 w200", "Idle")
global CatchText := MainGui.AddText("x+10 yp w120", "Catches: 0")

global Tabs := MainGui.AddTab3("x14 y+16 w620 h330", ["General", "Minigame", "Tuning", "Updates", "Log"])
global Edits := Map()
TabOf(sec) => (sec = "General" || sec = "Shake") ? 1 : (sec = "Minigame" || sec = "Detection") ? 2 : (sec = "Tuning") ? 3 : 4
for i in [1, 2, 3, 4] {
    Tabs.UseTab(i)
    first := true
    if i = 2 {
        MainGui.AddText("x30 y+14 w220", "Your rod")
        global RodPick := MainGui.AddComboBox("x+8 yp-3 w220 cBlack", ROD_NAMES)
        RodPick.Text := CFG["RodName"]
        rb := MainGui.AddButton("x+6 yp w70", "Use")
        rb.OnEvent("Click", (*) => ApplyRod(RodPick.Text))
        global RodInfo := MainGui.AddText("x258 y+4 w360 c8A93A0", RodText(CFG["RodName"]))
        first := false
    }
    for f in FIELDS {
        if (TabOf(f[1]) != i || f[5] = "hidden")
            continue
        opt := first ? "x30 y+14" : "x30 y+8"
        first := false
        MainGui.AddText(opt " w220", f[4])
        if (f[5] = "bool" || f[5] = "bool01") {
            cb := MainGui.AddCheckbox("x+8 yp", "")
            cb.Value := Flag(f[2]) ? 1 : 0
            Edits[f[2]] := cb
        } else {
            ed := MainGui.AddEdit("x+8 yp-3 w160 cBlack", CFG[f[2]])
            Edits[f[2]] := ed
        }
    }
    if i = 4 {
        b := MainGui.AddButton("x30 y+14 w180", "Check for update now")
        b.OnEvent("Click", (*) => UpdateCheck(true))
        MainGui.AddText("x30 y+10 w560 c8A93A0", "Updates come from github.com/semcornand/fischmacro. Settings are kept in " DATA
            " and shared with the Python version.")
    }
    sv := MainGui.AddButton("x30 y+14 w100", "Save")
    sv.OnEvent("Click", SaveFromGui)
}
Tabs.UseTab(5)
global LogBox := MainGui.AddEdit("x24 y+10 w596 h280 ReadOnly -Wrap +VScroll cBlack", "")
Tabs.UseTab()

SaveFromGui(*) {
    for f in FIELDS {
        if !Edits.Has(f[2])
            continue
        c := Edits[f[2]]
        if (f[5] = "bool")
            CFG[f[2]] := c.Value ? "true" : "false"
        else if (f[5] = "bool01")
            CFG[f[2]] := c.Value ? "1" : "0"
        else
            CFG[f[2]] := Trim(c.Value)
    }
    SaveSettings()
    Log("Settings saved.")
}

MainGui.OnEvent("Close", (*) => ExitApp())
MainGui.Show("w650 h560" (HasArg("--minimized") ? " Minimize" : ""))

;----------------------------------------------------------------------------------------------- hotkeys
try Hotkey HK("StartStop"), Toggle
try Hotkey HK("Reload"), (*) => Reload()
try Hotkey HK("Exit"), (*) => ExitApp()

Log(APP " AHK " VERSION " ready. " HK("StartStop") " starts/stops, " HK("Reload") " reloads, " HK("Exit") " exits.")
if !FileExist(PROFILE)
    SaveSettings()
if Flag("AutoCheck") {
    SetTimer () => UpdateCheck(), -3000
    SetTimer () => UpdateCheck(), 30 * 60 * 1000
}
try FileDelete A_ScriptDir "\semmacros_old.ahk"
for a in A_Args
    if (a = "--autostart")
        SetTimer Toggle, -1500
