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
global VERSION := "1.0.0"          ; AHK edition version (the Python one counts separately)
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
global G := {L: 0, W: 0, T: 0, H: 0}
Geometry() {
    global G
    left := RW / 3.3160, right := RW / 1.4317
    G.T := Round(RH / 1.1871), G.H := Max(6, Round(RH / 1.1512) - Round(RH / 1.1871))
    G.L := Round(left), G.W := Round(right - left)
}

; One look at the minigame -> {bar: true/false, bl, bw, fish (strip x or -1)}
Read() {
    Strip.Grab(RX + G.L, RY + G.T, G.W, G.H)
    rows := [Round(G.H * 0.3), Round(G.H * 0.5), Round(G.H * 0.7)]
    barCols := ColorList(CFG["BarLeftColor"] "," CFG["BarRightColor"])
    fishCols := ColorList(CFG["FishColor"])
    slack := Num("ColorSlack")
    btol := Num("BarColorTolerance") + slack
    ftol := Num("FishBarColorTolerance") + slack
    W := G.W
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
        if (Abs(r) > G.W * 0.35 && this.miss < 3) {   ; a jump that big is a misread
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
        r := Read()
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
    DutyAcc := 0, DutyT := 0
    rs := 2560 / Max(1, RW)
    trackL := 0, trackR := G.W
    loop {
        Check()
        r := Read()
        now := A_TickCount
        if r.bar {
            seenBar := true, lastSeen := now
            barW := barW ? barW * 0.8 + r.bw * 0.2 : r.bw
            bt.Update(r.bl + r.bw / 2)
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
    RX := 0, RY := 0, RW := Integer(A_Args[2]), RH := Integer(A_Args[3])
    Geometry()
    t := A_TickCount
    loop 20
        r := Read()
    FileAppend Format("bar={} bl={} bw={} fish={} strip L={} T={} W={} H={} ms/read={}`n", r.bar, r.bl, r.bw
        , r.fish, G.L, G.T, G.W, G.H, (A_TickCount - t) / 20), "*"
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
    for f in FIELDS {
        if TabOf(f[1]) != i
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
