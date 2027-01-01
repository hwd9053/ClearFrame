[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$det=[Windows.Media.FaceAnalysis.FaceDetector,Windows.Media.FaceAnalysis,ContentType=WindowsRuntime]
$found=[Windows.Media.FaceAnalysis.DetectedFace,Windows.Media.FaceAnalysis,ContentType=WindowsRuntime]
$bm=[Windows.Graphics.Imaging.SoftwareBitmap,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$fmt=[Windows.Graphics.Imaging.BitmapPixelFormat,Windows.Graphics.Imaging,ContentType=WindowsRuntime]::Gray8
$asTask=([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1})[0]
function Receive-Result($async,$type) {
 $task=$asTask.MakeGenericMethod($type).Invoke($null,@($async))
 $task.GetAwaiter().GetResult()
}
$fd=Receive-Result ($det::CreateAsync()) $det
$ft=[System.Collections.Generic.IList[int]].GetGenericTypeDefinition().MakeGenericType($found)
$reader=New-Object System.IO.BinaryReader([Console]::OpenStandardInput())
[Console]::WriteLine('READY')
while ($true) {
 $frame=$reader.ReadBytes(640*360)
 if ($frame.Length -ne 640*360) {break}
 $img=$bm::CreateCopyFromBuffer([System.Runtime.InteropServices.WindowsRuntime.WindowsRuntimeBufferExtensions]::AsBuffer($frame),$fmt,640,360)
 $rects=@(Receive-Result ($fd.DetectFacesAsync($img)) $ft | ForEach-Object {$b=$_.FaceBox; "$($b.X),$($b.Y),$($b.Width),$($b.Height)"})
 $img.Dispose()
 [Console]::WriteLine(($rects -join ';'))
}
