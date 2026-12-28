# Starts a Cloudflare quick tunnel to the running CSR tool (Streamlit on port 8501)
# and prints a public link teammates can open in a browser. Closing this window stops the link.

$ErrorActionPreference = 'Stop'
$Port = 8501
$Exe  = 'C:\Program Files (x86)\cloudflared\cloudflared.exe'

$Host.UI.RawUI.WindowTitle = 'CSR tool - team link (close this window to stop sharing)'

if (-not (Test-Path $Exe)) {
    Write-Host "cloudflared not found at $Exe. Install it with: winget install Cloudflare.cloudflared" -ForegroundColor Red
    Read-Host 'Press Enter to exit'; exit 1
}

if (-not (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)) {
    Write-Host "The CSR tool is not running on port $Port." -ForegroundColor Yellow
    Write-Host "Start the app first (e.g. run_v2.cmd), then run this file again." -ForegroundColor Yellow
    Read-Host 'Press Enter to exit'; exit 1
}

$url = $null; $live = $false; $proc = $null
# Quick links sometimes never go live on Cloudflare's side; retry with a fresh link (up to 4 tries).
for ($attempt = 1; $attempt -le 4 -and -not $live; $attempt++) {
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force; Start-Sleep 2 }
    Write-Host "Starting the team link (try $attempt of 4)..." -ForegroundColor Cyan
    $Log = Join-Path $env:TEMP ("team_link_{0}_{1}.log" -f (Get-Date -Format 'yyyyMMdd_HHmmss'), $attempt)
    # -NoNewWindow keeps cloudflared attached to this console, so closing the window stops it.
    $proc = Start-Process -FilePath $Exe -NoNewWindow -PassThru -RedirectStandardError $Log `
        -ArgumentList @('tunnel', '--no-autoupdate', '--protocol', 'http2', '--url', "http://localhost:$Port")

    $url = $null
    for ($i = 0; $i -lt 60 -and -not $url; $i++) {
        Start-Sleep 1
        if ($proc.HasExited) { break }
        $m = Select-String -Path $Log -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($m) { $url = $m.Matches[0].Value }
    }
    if (-not $url) { continue }

    # Wait until Cloudflare's DNS knows the new name (up to ~2.5 minutes).
    $hostName = $url -replace '^https://', ''
    Write-Host "Link created, waiting for it to go live..." -ForegroundColor Cyan
    for ($i = 0; $i -lt 30 -and -not $live; $i++) {
        try {
            $j = Invoke-RestMethod "https://cloudflare-dns.com/dns-query?name=$hostName&type=A" `
                -Headers @{ accept = 'application/dns-json' } -TimeoutSec 10
            if ($j.Status -eq 0 -and $j.Answer) { $live = $true; break }
        } catch {}
        Start-Sleep 5
    }
    if (-not $live) { Write-Host 'This link did not go live; trying a new one.' -ForegroundColor Yellow }
}

if (-not $live) {
    Write-Host "Could not get a working link after 4 tries. Check the internet connection and run again. Log: $Log" -ForegroundColor Red
    if ($proc -and -not $proc.HasExited) { Stop-Process -Id $proc.Id -Force }
    Read-Host 'Press Enter to exit'; exit 1
}

try { Set-Clipboard -Value $url } catch {}

Write-Host ''
Write-Host '==============================================================' -ForegroundColor Green
Write-Host "  Share this link with your team (copied to clipboard):"        -ForegroundColor Green
Write-Host "  $url"                                                         -ForegroundColor White
Write-Host '==============================================================' -ForegroundColor Green
Write-Host ''
Write-Host 'Keep this window open and the PC awake. Close the window to stop sharing.'
Write-Host 'The link changes every time you run this file.'

Wait-Process -Id $proc.Id
Write-Host 'The tunnel stopped.' -ForegroundColor Yellow
Read-Host 'Press Enter to exit'
