# Parallel resumable downloads of the owner-approved benchmark weights, with SHA-256 verification.
# Xet (huggingface_hub) hung with no network activity on this machine (2026-12-11); curl -C - per-file
# connections progress reliably. Idempotent: files whose hash matches are skipped.
$ErrorActionPreference = "Continue"
$cm = "E:\VIJAY SEKAR\ComfyUI\models"
$dw = "E:\VIJAY SEKAR\PanelFlow Studio\tools\model_benchmark\assets\dwpose"
New-Item -ItemType Directory -Force $dw | Out-Null
$files = @(
  @{ url="https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/diffusion_models/flux-2-klein-4b.safetensors"; dest="$cm\diffusion_models\flux-2-klein-4b.safetensors"; sha="ec3d4e733a771f61c052fb4856c48b336c55eaf2c65487c2a1faeb9bbda7a343" },
  @{ url="https://huggingface.co/Comfy-Org/Flux-2-Klein-4B/resolve/main/split_files/vae/flux2-vae.safetensors"; dest="$cm\vae\flux2-vae.safetensors"; sha="868fe7b343cc8f3a19dbcfcafbc3d5f888802be3f89bd81b65b3621a066ce8f3" },
  @{ url="https://huggingface.co/Comfy-Org/Z-Image/resolve/main/split_files/diffusion_models/z_image_int8_convrot.safetensors"; dest="$cm\diffusion_models\z_image_int8_convrot.safetensors"; sha="eb2b470694fbd9778f15efd309000ea0091312c018c10a352c120b1da9bf4279" },
  @{ url="https://huggingface.co/QuantStack/Qwen-Image-Edit-2509-GGUF/resolve/main/Qwen-Image-Edit-2509-Q4_K_M.gguf"; dest="$cm\diffusion_models\Qwen-Image-Edit-2509-Q4_K_M.gguf"; sha="08f27cdf3e760edef5136ab0afdb9d3ed7a2799bd730b8d5cd9ecb291d808425" },
  @{ url="https://huggingface.co/Comfy-Org/Qwen-Image/resolve/main/split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors"; dest="$cm\text_encoders\qwen_2.5_vl_7b_fp8_scaled.safetensors"; sha="cb5636d852a0ea6a9075ab1bef496c0db7aef13c02350571e388aea959c5c0b4" },
  @{ url="https://huggingface.co/Comfy-Org/Qwen-Image/resolve/main/split_files/vae/qwen_image_vae.safetensors"; dest="$cm\vae\qwen_image_vae.safetensors"; sha="a70580f0213e67967ee9c95f05bb400e8fb08307e017a924bf3441223e023d1f" },
  @{ url="https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors"; dest="$cm\checkpoints\sd_xl_base_1.0.safetensors"; sha="31e35c80fc4829d14f90153f4c74cd59c90b779f6afe05a74cd6120b893f7e5b" },
  @{ url="https://huggingface.co/xinsir/controlnet-union-sdxl-1.0/resolve/main/diffusion_pytorch_model.safetensors"; dest="$cm\controlnet\xinsir-controlnet-union-sdxl.safetensors"; sha="a9e13fd61f3193887791c8a0dd07a07202174dc47d5ddaea94ea1344f07c7467" },
  @{ url="https://huggingface.co/yzd-v/DWPose/resolve/main/dw-ll_ucoco_384.onnx"; dest="$dw\dw-ll_ucoco_384.onnx"; sha="724f4ff2439ed61afb86fb8a1951ec39c6220682803b4a8bd4f598cd913b1843" },
  @{ url="https://huggingface.co/yzd-v/DWPose/resolve/main/yolox_l.onnx"; dest="$dw\yolox_l.onnx"; sha="7860ae79de6c89a3c1eb72ae9a2756c0ccfbe04b7791bb5880afabd97855a411" }
)

function Test-Hash($f) {
  if (-not (Test-Path $f.dest)) { return $false }
  return (Get-FileHash $f.dest -Algorithm SHA256).Hash.ToLower() -eq $f.sha
}

foreach ($f in $files) {
  if (Test-Hash $f) { echo "SKIP (hash ok) $($f.dest)" }
  else {
    $argStr = "-L --fail --retry 5 -C - -o `"$($f.dest)`" `"$($f.url)`""
    $p = Start-Process curl.exe -ArgumentList $argStr -WindowStyle Hidden -RedirectStandardOutput "$($f.dest).stdout.log" -RedirectStandardError "$($f.dest).stderr.log" -PassThru
    $f.proc = $p
    echo "STARTED pid=$($p.Id) $($f.dest)"
  }
}

$lastTotal = 0
while ($true) {
  $running = $files | Where-Object { $_.proc -and -not $_.proc.HasExited }
  if (-not $running) { break }
  Start-Sleep -Seconds 60
  $total = 0
  foreach ($f in $files) { if (Test-Path $f.dest) { $total += (Get-Item $f.dest).Length } }
  $rate = [math]::Round(($total - $lastTotal) / 60 / 1MB, 2)
  $lastTotal = $total
  echo ("PROGRESS {0:N2} GB total, {1} MB/s aggregate, {2} downloads running" -f ($total/1GB), $rate, @($running).Count)
}

$bad = @()
foreach ($f in $files) {
  if (Test-Hash $f) { echo "VERIFIED $($f.dest)" } else { echo "MISMATCH/MISSING $($f.dest)"; $bad += $f }
}
foreach ($f in $bad) {
  echo "RETRY $($f.dest)"
  curl.exe -L --fail --retry 5 -C - -o $f.dest $f.url
  if (Test-Hash $f) { echo "VERIFIED AFTER RETRY $($f.dest)" } else { echo "STILL BAD $($f.dest)" }
}
echo "ALL DOWNLOADS DONE"