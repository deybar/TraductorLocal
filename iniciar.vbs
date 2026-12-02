Set WshShell = CreateObject("WScript.Shell")
Set FSO = CreateObject("Scripting.FileSystemObject")

strAppDir = FSO.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = strAppDir
strUser = WshShell.ExpandEnvironmentStrings("%USERNAME%")

strPython = "C:\Users\" & strUser & "\.audio_translator_venv\Scripts\pythonw.exe"
If Not FSO.FileExists(strPython) Then
    strPython = "C:\Users\" & strUser & "\.local_translator_venv\Scripts\pythonw.exe"
End If
If Not FSO.FileExists(strPython) Then
    strPython = "C:\Users\" & strUser & "\.local_translator_venv\Scripts\python.exe"
End If
If Not FSO.FileExists(strPython) Then
    strPython = strAppDir & "\.venv\Scripts\pythonw.exe"
End If
If Not FSO.FileExists(strPython) Then
    strPython = "pythonw.exe"
End If

' pythonw.exe no abre consola CMD; usar 1 (vbNormalFocus) evita enviar SW_HIDE a la ventana GUI de Qt.
' Solo ocultar (0 = vbHide) si se cae al fallback de python.exe con consola.
intWindowStyle = 1
If InStr(1, LCase(strPython), "pythonw.exe") = 0 Then
    intWindowStyle = 0
End If
strCommand = Chr(34) & strPython & Chr(34) & " " & Chr(34) & strAppDir & "\main.py" & Chr(34)
WshShell.Run strCommand, intWindowStyle, False

Set WshShell = Nothing
Set FSO = Nothing
