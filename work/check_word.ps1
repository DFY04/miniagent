$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    $doc = $word.Documents.Open('E:\agent-study\miniagent\work\开题报告\HW-26126573-丁凤阳.docx', $false, $true)
    $pages = $doc.ComputeStatistics(2)   # wdStatisticPages
    $words = $doc.ComputeStatistics(0)
    Write-Host "PAGES=$pages CHARS=$words"
    $doc.Close(0)
} finally {
    $word.Quit()
}
