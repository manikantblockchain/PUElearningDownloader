
# Parul University File Downloader
# This script uses Chrome DevTools Protocol (CDP) to intercept Firebase Storage URLs
# and download all PDF/PPT files from the subject page.

$OutputDir = "D:\CTRL Intelligence\Parul Downloads"
if (-not (Test-Path $OutputDir)) {
    New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
}

Write-Host "=== Parul University File Downloader ===" -ForegroundColor Cyan
Write-Host "Output directory: $OutputDir" -ForegroundColor Green

# -------------------------------------------------------
# We'll use the Chrome DevTools Protocol via WebSocket
# Find Chrome debug port if already running, else launch
# -------------------------------------------------------

# Check if Chrome is running with remote debugging
$debugPort = 9222
$cdpUrl = "http://localhost:$debugPort"

# Try to connect to existing CDP
try {
    $pagesResponse = Invoke-RestMethod -Uri "$cdpUrl/json" -ErrorAction Stop
    Write-Host "Connected to existing Chrome debug session!" -ForegroundColor Green
} catch {
    Write-Host "Chrome not in debug mode. Please run Chrome with --remote-debugging-port=9222" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Run this command in a new terminal:" -ForegroundColor White
    Write-Host '& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="%TEMP%\chrome_debug"' -ForegroundColor Yellow
    Write-Host ""
    Write-Host "Then log into Parul University and come back here." -ForegroundColor White
    pause
    $pagesResponse = Invoke-RestMethod -Uri "$cdpUrl/json" -ErrorAction Stop
}

Write-Host "Found $($pagesResponse.Count) browser pages" -ForegroundColor Green

# Find the Parul University tab
$parulPage = $pagesResponse | Where-Object { $_.url -like "*paruluniversity*" } | Select-Object -First 1

if (-not $parulPage) {
    Write-Host "Parul University tab not found! Please navigate to the subject page first." -ForegroundColor Red
    Write-Host "URL: https://elearning.paruluniversity.ac.in/classrooms/691dda5b7a768f436da5c995/subjects/691f68dfd758dcbaa2b7af34" -ForegroundColor Yellow
    pause
    exit 1
}

Write-Host "Found Parul tab: $($parulPage.url)" -ForegroundColor Green
Write-Host "WebSocket URL: $($parulPage.webSocketDebuggerUrl)" -ForegroundColor DarkGray

# -------------------------------------------------------
# Connect via WebSocket and inject JS to intercept URLs
# -------------------------------------------------------
Add-Type -AssemblyName System.Net.WebSockets
Add-Type -AssemblyName System.Threading

$wsUrl = $parulPage.webSocketDebuggerUrl
$ws = New-Object System.Net.WebSockets.ClientWebSocket
$cts = New-Object System.Threading.CancellationTokenSource
$uri = New-Object System.Uri($wsUrl)

Write-Host "Connecting to WebSocket..." -ForegroundColor Yellow
$connectTask = $ws.ConnectAsync($uri, $cts.Token)
$connectTask.Wait()
Write-Host "WebSocket connected!" -ForegroundColor Green

# Helper functions for CDP
$messageId = 1
function Send-CDPCommand {
    param($method, $params = @{})
    
    $script:messageId++
    $msg = @{
        id = $script:messageId
        method = $method
        params = $params
    } | ConvertTo-Json -Depth 10 -Compress
    
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($msg)
    $segment = New-Object System.ArraySegment[byte] (,$bytes)
    $ws.SendAsync($segment, [System.Net.WebSockets.WebSocketMessageType]::Text, $true, $cts.Token).Wait()
    
    return $script:messageId
}

function Receive-CDPResponse {
    param([int]$timeoutMs = 5000)
    
    $buffer = New-Object byte[] 65536
    $segment = New-Object System.ArraySegment[byte] (,$buffer)
    $result = ""
    
    $deadline = [DateTime]::Now.AddMilliseconds($timeoutMs)
    while ([DateTime]::Now -lt $deadline) {
        if ($ws.State -ne [System.Net.WebSockets.WebSocketState]::Open) { break }
        
        $receiveTask = $ws.ReceiveAsync($segment, $cts.Token)
        if ($receiveTask.Wait(1000)) {
            $count = $receiveTask.Result.Count
            $result += [System.Text.Encoding]::UTF8.GetString($buffer, 0, $count)
            if ($receiveTask.Result.EndOfMessage) { break }
        }
    }
    return $result
}

# Enable Network tracking
Write-Host "Enabling network monitoring..." -ForegroundColor Yellow
Send-CDPCommand -method "Network.enable"
Start-Sleep -Milliseconds 500

# Inject JavaScript hook
$jsHook = @'
(function() {
    window._parulUrls = window._parulUrls || [];
    
    // Hook fetch
    if (!window._fetchHooked) {
        const origFetch = window.fetch;
        window.fetch = async function(...args) {
            const url = typeof args[0] === 'string' ? args[0] : (args[0] && args[0].url) || '';
            if (url && (url.includes('firebasestorage') || url.includes('storage.googleapis') || url.includes('.pdf') || url.includes('.pptx'))) {
                window._parulUrls.push({type: 'fetch', url: url, time: new Date().toISOString()});
                console.log('[PARUL_URL]', url);
            }
            return origFetch.apply(this, args);
        };
        window._fetchHooked = true;
    }
    
    // Hook XHR
    if (!window._xhrHooked) {
        const origOpen = XMLHttpRequest.prototype.open;
        XMLHttpRequest.prototype.open = function(method, url) {
            if (url && (url.includes('firebasestorage') || url.includes('storage.googleapis') || url.includes('.pdf') || url.includes('.pptx'))) {
                window._parulUrls.push({type: 'xhr', url: url, time: new Date().toISOString()});
                console.log('[PARUL_URL]', url);
            }
            return origOpen.apply(this, arguments);
        };
        window._xhrHooked = true;
    }
    
    return 'Hooks installed: ' + new Date().toISOString();
})()
'@

Write-Host "Installing URL interceptor hooks in page..." -ForegroundColor Yellow
$hookId = Send-CDPCommand -method "Runtime.evaluate" -params @{
    expression = $jsHook
    returnByValue = $true
}
$hookResponse = Receive-CDPResponse -timeoutMs 3000
Write-Host "Hook response: $hookResponse" -ForegroundColor DarkGray

Write-Host ""
Write-Host "=== SETUP COMPLETE ===" -ForegroundColor Green
Write-Host ""
Write-Host "Now do the following in the Parul University browser tab:" -ForegroundColor White  
Write-Host "1. Click on each document section (Orientation Booklet, Course Outcome, etc.)" -ForegroundColor White
Write-Host "2. Click 'Click to View' for each document" -ForegroundColor White
Write-Host "3. Wait 5-10 seconds for the PDF to load" -ForegroundColor White
Write-Host "4. Come back here and press ENTER to capture the URLs" -ForegroundColor White
Write-Host ""
Write-Host "This script will monitor network requests and extract Firebase Storage URLs." -ForegroundColor Cyan
Write-Host ""

$capturedUrls = @{}

# Monitor loop
Write-Host "Monitoring network requests... (Close this window when done)" -ForegroundColor Yellow
Write-Host ""

# Listen for network events in background
$networkJob = Start-Job -ScriptBlock {
    param($wsUrl, $outputDir)
    
    Add-Type -AssemblyName System.Net.WebSockets
    Add-Type -AssemblyName System.Threading
    
    $ws2 = New-Object System.Net.WebSockets.ClientWebSocket
    $cts2 = New-Object System.Threading.CancellationTokenSource
    $uri2 = New-Object System.Uri($wsUrl)
    $ws2.ConnectAsync($uri2, $cts2.Token).Wait()
    
    $captured = @()
    $buffer = New-Object byte[] 131072
    $segment = New-Object System.ArraySegment[byte] (,$buffer)
    
    $deadline = [DateTime]::Now.AddMinutes(30)
    while ([DateTime]::Now -lt $deadline -and $ws2.State -eq [System.Net.WebSockets.WebSocketState]::Open) {
        try {
            $receiveTask = $ws2.ReceiveAsync($segment, $cts2.Token)
            if ($receiveTask.Wait(2000)) {
                $count = $receiveTask.Result.Count
                $msg = [System.Text.Encoding]::UTF8.GetString($buffer, 0, $count)
                
                # Check for Firebase URLs in network requests
                if ($msg -match '"Network.requestWillBeSent"' -or $msg -match '"Network.responseReceived"') {
                    if ($msg -match 'firebasestorage|storage\.googleapis') {
                        $urlMatch = [regex]::Match($msg, '"url"\s*:\s*"(https://(?:firebasestorage|storage\.googleapis)[^"]+)"')
                        if ($urlMatch.Success) {
                            $url = $urlMatch.Groups[1].Value
                            if ($captured -notcontains $url) {
                                $captured += $url
                                Write-Output "[FOUND URL] $url"
                                # Save to file
                                Add-Content -Path "$outputDir\captured_urls.txt" -Value $url
                            }
                        }
                    }
                }
            }
        } catch { }
    }
    
    return $captured
} -ArgumentList $wsUrl, $OutputDir

Write-Host "Background network monitor started." -ForegroundColor Green
Write-Host ""
Write-Host ">>> IN THE BROWSER: Open each document one by one (Click to View) <<<" -ForegroundColor Yellow -BackgroundColor DarkBlue
Write-Host ""

# Poll for captured URLs and also check JS hook
$downloadedFiles = @()

while ($true) {
    $key = $null
    if ([Console]::KeyAvailable) {
        $key = [Console]::ReadKey($true)
    }
    
    # Check background job output
    $jobOutput = Receive-Job -Job $networkJob 2>$null
    foreach ($line in $jobOutput) {
        if ($line -like "[FOUND URL]*") {
            $url = $line -replace "\[FOUND URL\] ", ""
            Write-Host "CAPTURED: $url" -ForegroundColor Green
        }
    }
    
    # Check JS-captured URLs
    $checkId = Send-CDPCommand -method "Runtime.evaluate" -params @{
        expression = "JSON.stringify(window._parulUrls || [])"
        returnByValue = $true
    }
    $checkResponse = Receive-CDPResponse -timeoutMs 1000
    
    if ($checkResponse -match '"value"\s*:\s*"(\[.*?\])"') {
        $urlsJson = $Matches[1] -replace '\\(["\\])', '$1'
        try {
            $urls = $urlsJson | ConvertFrom-Json
            if ($urls.Count -gt 0) {
                foreach ($urlObj in $urls) {
                    if ($capturedUrls.Keys -notcontains $urlObj.url) {
                        $capturedUrls[$urlObj.url] = $urlObj
                        Write-Host "JS CAPTURED ($($urlObj.type)): $($urlObj.url)" -ForegroundColor Cyan
                    }
                }
            }
        } catch {}
    }
    
    # Also check performance API
    $perfId = Send-CDPCommand -method "Runtime.evaluate" -params @{
        expression = @'
(function() {
    const entries = performance.getEntriesByType('resource');
    const found = entries.map(e => e.name).filter(u => 
        u.includes('firebasestorage') || 
        u.includes('storage.googleapis') ||
        u.includes('blob:') ||
        u.includes('.pdf') ||
        u.includes('.pptx')
    );
    return JSON.stringify([...new Set(found)]);
})()
'@
        returnByValue = $true
    }
    $perfResponse = Receive-CDPResponse -timeoutMs 1000
    
    if ($perfResponse -match '"value"\s*:\s*"(\[.*?\])"') {
        $perfJson = $Matches[1] -replace '\\(["\\])', '$1'
        try {
            $perfUrls = $perfJson | ConvertFrom-Json
            if ($perfUrls.Count -gt 0) {
                foreach ($url in $perfUrls) {
                    if ($capturedUrls.Keys -notcontains $url) {
                        $capturedUrls[$url] = @{type="perf"; url=$url}
                        Write-Host "PERF CAPTURED: $url" -ForegroundColor Magenta
                        
                        # Download immediately
                        $filename = "file_$(Get-Date -Format 'HHmmss').pdf"
                        if ($url -match '/o/(.+?)\?') {
                            $filename = [System.Uri]::UnescapeDataString($Matches[1]) -replace '[/\\]', '_'
                        }
                        $outputPath = Join-Path $OutputDir $filename
                        Write-Host "Downloading to: $outputPath" -ForegroundColor Yellow
                        try {
                            Invoke-WebRequest -Uri $url -OutFile $outputPath -UserAgent "Mozilla/5.0"
                            Write-Host "DOWNLOADED: $filename" -ForegroundColor Green
                            $downloadedFiles += $filename
                        } catch {
                            Write-Host "Download failed: $_" -ForegroundColor Red
                        }
                    }
                }
            }
        } catch {}
    }
    
    if ($key -and $key.Key -eq [ConsoleKey]::Escape) {
        Write-Host "Exiting..." -ForegroundColor Red
        break
    }
    
    # Show status
    if ($capturedUrls.Count -gt 0) {
        Write-Host "`r[$(Get-Date -Format 'HH:mm:ss')] Captured $($capturedUrls.Count) URLs, Downloaded $($downloadedFiles.Count) files. Press ESC when done." -NoNewline -ForegroundColor Cyan
    } else {
        Write-Host "`r[$(Get-Date -Format 'HH:mm:ss')] Waiting for URLs... (Open documents in browser) Press ESC to stop." -NoNewline -ForegroundColor Yellow
    }
    
    Start-Sleep -Milliseconds 500
}

# Summary
Write-Host ""
Write-Host ""
Write-Host "=== DOWNLOAD SUMMARY ===" -ForegroundColor Cyan
Write-Host "Total unique URLs captured: $($capturedUrls.Count)" -ForegroundColor Green
Write-Host "Files saved to: $OutputDir" -ForegroundColor Green
Write-Host ""

if ($capturedUrls.Count -gt 0) {
    Write-Host "Captured URLs:" -ForegroundColor White
    $capturedUrls.Keys | ForEach-Object { Write-Host "  - $_" -ForegroundColor Gray }
}

# Save all URLs to file
$urlsFile = Join-Path $OutputDir "all_captured_urls.txt"
$capturedUrls.Keys | Out-File -FilePath $urlsFile
Write-Host ""
Write-Host "All URLs saved to: $urlsFile" -ForegroundColor Green

Stop-Job -Job $networkJob 2>$null
$ws.CloseAsync([System.Net.WebSockets.WebSocketCloseStatus]::NormalClosure, "", $cts.Token).Wait() 2>$null
