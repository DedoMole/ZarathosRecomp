# Combat input loop for PS2X_PAD_SCRIPT in the first level, dot-sourced by ab_gameplay.ps1 and used
# for VU1 recording runs: one 6-second cycle after another of walking, light/heavy attacks, chain
# attack, block, shotgun, jump / double jump, grab / penance stare and retribution.
# PAL controls (SLES-54317): SQUARE light attack, TRIANGLE heavy attack, L2 chain (link) attack,
# R1 block (held), R2 shotgun, CROSS jump (twice = double jump), CIRCLE grab / penance stare,
# L1 retribution.
# Times are written with the invariant culture: with a Portuguese locale "{0}" -f 108.5 gives
# "108,5", and the comma is the event separator of PS2X_PAD_SCRIPT.
function Format-PadTime([double]$t) { $t.ToString([System.Globalization.CultureInfo]::InvariantCulture) }

# -Air (2026-12-05): every other cycle is an air-combo cycle instead (jump + light/heavy in the
# air, double jump + attacks, shotgun in the air, a ground combo into the chain attack and a power),
# the fights where the frame rate fell the most.
function Get-CombatPadEvents([double]$From = 108, [double]$To = 260, [switch]$Air) {
    $dirs = "LLEFT", "LUP", "LRIGHT", "LDOWN"
    $powers = "CIRCLE", "L1", "SQUARE+TRIANGLE"
    $groundCycle = @(
        @(0.0, "SQUARE", 120), @(0.35, "SQUARE", 120), @(0.7, "TRIANGLE", 150),
        @(1.2, "DIR", 900),
        @(2.2, "L2", 150),
        @(2.6, "R1", 900),
        @(3.6, "R2", 150),
        @(4.0, "CROSS", 120), @(4.25, "CROSS", 120),
        @(4.7, "POWER", 150),
        @(5.1, "DIR2", 600))
    $airCycle = @(
        @(0.0, "CROSS", 120), @(0.3, "SQUARE", 100), @(0.55, "SQUARE", 100), @(0.8, "TRIANGLE", 150),
        @(1.5, "CROSS", 120), @(1.7, "CROSS", 120), @(2.0, "SQUARE", 100), @(2.25, "TRIANGLE", 150),
        @(2.9, "DIR", 600),
        @(3.6, "CROSS", 120), @(3.85, "R2", 150),
        @(4.3, "SQUARE", 100), @(4.5, "SQUARE", 100), @(4.7, "SQUARE", 100), @(4.9, "TRIANGLE", 150),
        @(5.3, "L2", 150),
        @(5.6, "POWER", 150))
    $events = @()
    $k = 0
    for ($t = $From; $t -lt $To; $t += 6) {
        $cycle = if ($Air -and ($k % 2) -eq 1) { $airCycle } else { $groundCycle }
        foreach ($e in $cycle) {
            $button = switch ($e[1]) {
                "DIR" { $dirs[$k % 4] }
                "DIR2" { $dirs[($k + 2) % 4] }
                "POWER" { $powers[$k % 3] }
                default { $e[1] }
            }
            $events += "$(Format-PadTime ($t + $e[0])):${button}:$($e[2])"
        }
        $k++
    }
    $events
}
