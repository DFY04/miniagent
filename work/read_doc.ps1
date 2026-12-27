$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open('E:\迅雷下载\任务书(1).doc', $false, $true)
    $text = $doc.Content.Text
    $doc.Close(0)
    [System.IO.File]::WriteAllText('E:\agent-study\miniagent\work\renwushu.txt', $text, [System.Text.Encoding]::UTF8)
    Write-Host 'OK'
} finally {
    $word.Quit()
}
