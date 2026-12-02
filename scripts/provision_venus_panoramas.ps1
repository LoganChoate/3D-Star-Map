param(
    [Parameter(Mandatory = $true)]
    [string]$SourceDirectory
)

$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath $SourceDirectory).Path
$library = Join-Path $env:LOCALAPPDATA 'Galaxy Map/surface-library/v1'
$manifest = Join-Path $PSScriptRoot '../assets/venus/landing-sites.json'
$records = Get-Content -LiteralPath $manifest -Raw | ConvertFrom-Json

function Confirm-Panorama([string]$File, $Asset) {
    if ((Get-Item -LiteralPath $File).Length -ne $Asset.bytes -or
        (Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ne $Asset.sha256) {
        throw "The Venera panorama differs from the reviewed copy: $File"
    }
}

foreach ($record in $records) {
    $name = $record.file
    if ($name -notin @('venera-13.panorama','venera-14.panorama')) { throw "Unexpected panorama filename: $name" }
    Confirm-Panorama (Join-Path $source $name) $record.asset
    $existing = Join-Path $library $name
    if (Test-Path -LiteralPath $existing) { Confirm-Panorama $existing $record.asset }
}

New-Item -Path $library -ItemType Directory -Force | Out-Null
foreach ($record in $records) {
    $destination = Join-Path $library $record.file
    if (!(Test-Path -LiteralPath $destination)) {
        $staged = $destination + '.' + [Guid]::NewGuid() + '.tmp'
        try {
            Copy-Item -LiteralPath (Join-Path $source $record.file) -Destination $staged
            Confirm-Panorama $staged $record.asset
            [IO.File]::Move($staged,$destination)
        } finally {
            if (Test-Path -LiteralPath $staged) { Remove-Item -LiteralPath $staged }
        }
    }
    Confirm-Panorama $destination $record.asset
    [pscustomobject]@{file=$destination;bytes=$record.asset.bytes;sha256=$record.asset.sha256}
}
