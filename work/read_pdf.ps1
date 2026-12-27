$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open('E:\迅雷下载\fd10b6d4164c6b9a2df59ad2bba66b1f-丁凤阳.pdf', $false, $true)
    $text = $doc.Content.Text
    $doc.Close(0)
    [System.IO.File]::WriteAllText('E:\agent-study\miniagent\work\dingfengyang_pdf.txt', $text, [System.Text.Encoding]::UTF8)
    Write-Host 'OK'
} finally {
    $word.Quit()
}
