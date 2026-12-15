param(
    [Parameter(Mandatory)] [string] $CandidateDirectory,
    [Parameter(Mandatory)] [string] $DestinationDirectory,
    [Parameter(Mandatory)] [ValidatePattern('^[a-fA-F0-9]{40}$')] [string] $CertificateThumbprint
)

$ErrorActionPreference = 'Stop'
$candidate = (Resolve-Path -LiteralPath $CandidateDirectory).Path
$destination = (New-Item -ItemType Directory -Path $DestinationDirectory -Force).FullName
$binaryName = 'mariana-decks-win-x64.zip'
$sourceName = 'mariana-decks-source.zip'
$signTool = (Get-Command signtool.exe -ErrorAction Stop).Source
$checksums = Get-Content -LiteralPath (Join-Path $candidate 'SHA256SUMS')

foreach ($name in @($binaryName, $sourceName)) {
    $expected = $checksums | Where-Object { $_ -cmatch ('^[a-fA-F0-9]{64}  ' + [regex]::Escape($name) + '$') }
    $actual = (Get-FileHash -LiteralPath (Join-Path $candidate $name) -Algorithm SHA256).Hash
    if (@($expected).Count -ne 1 -or $actual -ine $expected.Substring(0, 64)) {
        throw "Candidate checksum does not match: $name"
    }
}

$stage = Join-Path ([IO.Path]::GetTempPath()) ("mariana-decks-sign-" + [guid]::NewGuid().ToString('N'))
try {
    Expand-Archive -LiteralPath (Join-Path $candidate $binaryName) -DestinationPath $stage
    $exe = Join-Path $stage 'mixxx.exe'
    if ([Diagnostics.FileVersionInfo]::GetVersionInfo($exe).ProductName -ne 'Mariana Decks') {
        throw "Unexpected companion executable branding."
    }
    & $signTool sign /sha1 $CertificateThumbprint /fd SHA256 /tr https://timestamp.digicert.com /td SHA256 $exe
    if ($LASTEXITCODE -ne 0) { throw 'Authenticode signing failed.' }
    & $signTool verify /pa /all $exe
    if ($LASTEXITCODE -ne 0) { throw 'Authenticode verification failed.' }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $signedZip = Join-Path $destination $binaryName
    if (Test-Path -LiteralPath $signedZip) { throw 'The signed output archive already exists.' }
    [IO.Compression.ZipFile]::CreateFromDirectory($stage, $signedZip)
    Copy-Item -LiteralPath (Join-Path $candidate $sourceName) -Destination $destination
    foreach ($name in @($binaryName, $sourceName)) {
        $hash = Get-FileHash -LiteralPath (Join-Path $destination $name) -Algorithm SHA256
        "$($hash.Hash.ToLowerInvariant())  $name"
    }
} finally {
    if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
}
