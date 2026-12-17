# Claude Code status line with colored usage bars
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$raw = [Console]::In.ReadToEnd()
try { $d = $raw | ConvertFrom-Json } catch { Write-Output "statusline: bad json"; exit 0 }

$E = [char]27
$reset = "$E[0m"
$dim = "$E[2m"
$sep = " $dim|$reset "

# Each bar has its own color; any bar turns red at >= 80% as a warning
function Get-Bar([string]$label, [double]$pct, $resetsAt, [int]$baseColor) {
    $width = 10
    $filled = [int][Math]::Round([Math]::Min([Math]::Max($pct, 0), 100) / 100 * $width)
    if ($pct -ge 80) { $color = "$E[38;5;196m" } else { $color = "$E[38;5;${baseColor}m" }
    $bar = ([string][char]0x2588 * $filled) + ([string][char]0x2591 * ($width - $filled))
    $s = "{0} {1}{2} {3:N0}%{4}" -f $label, $color, $bar, $pct, $reset
    if ($resetsAt) {
        try {
            $t = [DateTimeOffset]::FromUnixTimeSeconds([long]$resetsAt).LocalDateTime
            $s += " $dim" + $t.ToString("HH:mm ddd") + $reset
        } catch {}
    }
    return $s
}

$parts = @()
if ($d.model.display_name) { $parts += "$E[36m" + $d.model.display_name + $reset }

$ctx = $d.context_window.used_percentage
if ($null -ne $ctx) { $parts += Get-Bar "ctx" ([double]$ctx) $null 141 }

$five = $d.rate_limits.five_hour
if ($five -and $null -ne $five.used_percentage) { $parts += Get-Bar "5h" ([double]$five.used_percentage) $five.resets_at 75 }

$week = $d.rate_limits.seven_day
if ($week -and $null -ne $week.used_percentage) { $parts += Get-Bar "7d" ([double]$week.used_percentage) $week.resets_at 214 }

$cost = $d.cost.total_cost_usd
if ($null -ne $cost) { $parts += ("$dim" + '${0:N2}' -f [double]$cost) + $reset }

Write-Output ($parts -join $sep)
