Option Explicit
Dim fso, shell, shortcut, desktop, folder, target, iconPath
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")
folder = fso.GetParentFolderName(WScript.ScriptFullName)
desktop = shell.SpecialFolders("Desktop")
If fso.FileExists(folder & "\SATVEX.exe") Then
    target = folder & "\SATVEX.exe"
Else
    target = folder & "\Launch_SATVEX.bat"
End If
Set shortcut = shell.CreateShortcut(desktop & "\SATVEX.lnk")
shortcut.TargetPath = target
shortcut.WorkingDirectory = folder
shortcut.Description = "Open your SATVEX personal productivity assistant"
iconPath = folder & "\assets\satvex.ico"
If fso.FileExists(iconPath) Then shortcut.IconLocation = iconPath
shortcut.Save
MsgBox "SATVEX desktop shortcut created.", 64, "SATVEX"
