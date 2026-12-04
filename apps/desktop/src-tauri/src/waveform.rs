// PanelFlow Studio — Native High-Performance Audio Waveform Generator
// Direct Rust implementation ported and optimized from Clypra
// Computes frame-accurate Peak Amplitude and RMS Energy across N bins

use serde::{Deserialize, Serialize};
use std::fs::File;
use std::io::{BufReader, Read, Seek, SeekFrom};
use std::path::Path;

#[derive(Serialize, Deserialize, Debug, Clone)]
pub struct WaveformData {
    pub peaks: Vec<f32>,
    pub rms: Vec<f32>,
    pub duration_seconds: f64,
    pub sample_rate: u32,
    pub channels: u16,
    pub total_samples: u64,
}

#[derive(Debug)]
struct WavHeader {
    audio_format: u16, // 1 = PCM, 3 = IEEE Float
    channels: u16,
    sample_rate: u32,
    bits_per_sample: u16,
    data_offset: u64,
    data_size: u64,
}

fn parse_wav_header<R: Read + Seek>(reader: &mut R) -> Result<WavHeader, String> {
    let mut header = [0u8; 12];
    reader
        .read_exact(&mut header)
        .map_err(|e| format!("Failed to read RIFF header: {e}"))?;

    if &header[0..4] != b"RIFF" || &header[8..12] != b"WAVE" {
        return Err("Not a valid RIFF/WAVE audio file.".to_string());
    }

    let mut audio_format = 0u16;
    let mut channels = 0u16;
    let mut sample_rate = 0u32;
    let mut bits_per_sample = 0u16;
    let mut data_offset = 0u64;
    let mut data_size = 0u64;
    let mut found_fmt = false;
    let mut found_data = false;

    while !found_data {
        let mut chunk_id = [0u8; 4];
        if reader.read_exact(&mut chunk_id).is_err() {
            break;
        }

        let mut size_buf = [0u8; 4];
        reader
            .read_exact(&mut size_buf)
            .map_err(|e| format!("Failed to read chunk size: {e}"))?;
        let chunk_size = u32::from_le_bytes(size_buf) as u64;

        match &chunk_id {
            b"fmt " => {
                let mut fmt_data = [0u8; 16];
                reader
                    .read_exact(&mut fmt_data)
                    .map_err(|e| format!("Failed to read fmt chunk: {e}"))?;

                audio_format = u16::from_le_bytes([fmt_data[0], fmt_data[1]]);
                channels = u16::from_le_bytes([fmt_data[2], fmt_data[3]]);
                sample_rate = u32::from_le_bytes([fmt_data[4], fmt_data[5], fmt_data[6], fmt_data[7]]);
                bits_per_sample = u16::from_le_bytes([fmt_data[14], fmt_data[15]]);

                found_fmt = true;

                // Skip any extra format bytes
                if chunk_size > 16 {
                    reader
                        .seek(SeekFrom::Current((chunk_size - 16) as i64))
                        .map_err(|e| format!("Seek failed in fmt: {e}"))?;
                }
            }
            b"data" => {
                data_offset = reader
                    .stream_position()
                    .map_err(|e| format!("Failed to get data offset: {e}"))?;
                data_size = chunk_size;
                found_data = true;
            }
            _ => {
                // Skip unknown chunk
                reader
                    .seek(SeekFrom::Current(chunk_size as i64))
                    .map_err(|e| format!("Seek failed skipping chunk: {e}"))?;
            }
        }
    }

    if !found_fmt || !found_data {
        return Err("WAV file is missing required fmt or data chunk.".to_string());
    }

    if audio_format != 1 && audio_format != 3 {
        return Err(format!("Unsupported WAV audio format code: {audio_format} (only PCM and IEEE float are supported)"));
    }

    Ok(WavHeader {
        audio_format,
        channels,
        sample_rate,
        bits_per_sample,
        data_offset,
        data_size,
    })
}

pub fn extract_waveform_from_reader<R: Read + Seek>(
    mut reader: R,
    bins: u32,
) -> Result<WaveformData, String> {
    let header = parse_wav_header(&mut reader)?;
    let num_bins = bins.clamp(10, 4000) as usize;

    reader
        .seek(SeekFrom::Start(header.data_offset))
        .map_err(|e| format!("Seek to audio data failed: {e}"))?;

    let bytes_per_sample = (header.bits_per_sample / 8) as usize;
    let bytes_per_frame = bytes_per_sample * header.channels as usize;

    if bytes_per_frame == 0 {
        return Err("Invalid WAV frame size (0 bytes).".to_string());
    }

    let total_frames = header.data_size / bytes_per_frame as u64;
    let duration_seconds = total_frames as f64 / header.sample_rate as f64;

    if total_frames == 0 {
        return Ok(WaveformData {
            peaks: vec![0.0; num_bins],
            rms: vec![0.0; num_bins],
            duration_seconds: 0.0,
            sample_rate: header.sample_rate,
            channels: header.channels,
            total_samples: 0,
        });
    }

    // Read audio data and convert to mono float samples [-1.0 .. 1.0]
    let mut raw_bytes = vec![0u8; header.data_size as usize];
    reader
        .read_exact(&mut raw_bytes)
        .map_err(|e| format!("Failed to read raw audio data: {e}"))?;

    let frames_count = total_frames as usize;
    let mut mono_samples: Vec<f32> = Vec::with_capacity(frames_count);

    let num_ch = header.channels as usize;

    if header.audio_format == 1 && header.bits_per_sample == 16 {
        // 16-bit PCM Signed Integer
        for frame_idx in 0..frames_count {
            let mut sum_ch = 0.0f32;
            for ch in 0..num_ch {
                let offset = (frame_idx * num_ch + ch) * 2;
                if offset + 1 < raw_bytes.len() {
                    let s = i16::from_le_bytes([raw_bytes[offset], raw_bytes[offset + 1]]);
                    sum_ch += s as f32 / 32768.0;
                }
            }
            mono_samples.push(sum_ch / num_ch as f32);
        }
    } else if header.audio_format == 3 && header.bits_per_sample == 32 {
        // 32-bit IEEE Float
        for frame_idx in 0..frames_count {
            let mut sum_ch = 0.0f32;
            for ch in 0..num_ch {
                let offset = (frame_idx * num_ch + ch) * 4;
                if offset + 3 < raw_bytes.len() {
                    let s = f32::from_le_bytes([
                        raw_bytes[offset],
                        raw_bytes[offset + 1],
                        raw_bytes[offset + 2],
                        raw_bytes[offset + 3],
                    ]);
                    sum_ch += s;
                }
            }
            mono_samples.push(sum_ch / num_ch as f32);
        }
    } else {
        return Err(format!(
            "Unsupported sample format: {} bits, format {}",
            header.bits_per_sample, header.audio_format
        ));
    }

    // Partition samples into N bins and calculate Peak & RMS
    let mut peaks = Vec::with_capacity(num_bins);
    let mut rms = Vec::with_capacity(num_bins);

    let samples_per_bin = (mono_samples.len() as f64 / num_bins as f64).max(1.0);

    for bin_idx in 0..num_bins {
        let start_idx = (bin_idx as f64 * samples_per_bin) as usize;
        let end_idx = (((bin_idx + 1) as f64 * samples_per_bin) as usize).min(mono_samples.len());

        if start_idx >= mono_samples.len() || start_idx >= end_idx {
            peaks.push(0.0);
            rms.push(0.0);
            continue;
        }

        let slice = &mono_samples[start_idx..end_idx];
        let mut max_abs = 0.0f32;
        let mut sum_sq = 0.0f64;

        for &sample in slice {
            let abs_val = sample.abs();
            if abs_val > max_abs {
                max_abs = abs_val;
            }
            sum_sq += (sample as f64) * (sample as f64);
        }

        let count = slice.len() as f64;
        let rms_val = (sum_sq / count).sqrt() as f32;

        peaks.push(max_abs.min(1.0));
        rms.push(rms_val.min(1.0));
    }

    Ok(WaveformData {
        peaks,
        rms,
        duration_seconds,
        sample_rate: header.sample_rate,
        channels: header.channels,
        total_samples: total_frames,
    })
}

pub fn extract_audio_waveform<P: AsRef<Path>>(
    path: P,
    bins: u32,
) -> Result<WaveformData, String> {
    let file = File::open(&path).map_err(|e| format!("Cannot open audio file {:?}: {e}", path.as_ref()))?;
    let reader = BufReader::new(file);
    extract_waveform_from_reader(reader, bins)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn build_synthetic_wav(samples: &[i16], sample_rate: u32, channels: u16) -> Vec<u8> {
        let mut out = Vec::new();
        // RIFF header
        out.extend_from_slice(b"RIFF");
        let file_size = 36 + samples.len() * 2;
        out.extend_from_slice(&(file_size as u32).to_le_bytes());
        out.extend_from_slice(b"WAVE");

        // fmt chunk
        out.extend_from_slice(b"fmt ");
        out.extend_from_slice(&16u32.to_le_bytes()); // subchunk1 size
        out.extend_from_slice(&1u16.to_le_bytes()); // PCM
        out.extend_from_slice(&channels.to_le_bytes());
        out.extend_from_slice(&sample_rate.to_le_bytes());
        let byte_rate = sample_rate * channels as u32 * 2;
        out.extend_from_slice(&byte_rate.to_le_bytes());
        let block_align = channels * 2;
        out.extend_from_slice(&block_align.to_le_bytes());
        out.extend_from_slice(&16u16.to_le_bytes()); // 16-bit

        // data chunk
        out.extend_from_slice(b"data");
        let data_size = (samples.len() * 2) as u32;
        out.extend_from_slice(&data_size.to_le_bytes());

        for &s in samples {
            out.extend_from_slice(&s.to_le_bytes());
        }

        out
    }

    #[test]
    fn test_extract_waveform_peak_and_rms() {
        // Generate a 440 Hz sine wave at 48 kHz (1 second = 48,000 samples)
        let sample_rate = 48000;
        let mut samples = Vec::with_capacity(sample_rate as usize);
        for i in 0..sample_rate {
            let t = i as f32 / sample_rate as f32;
            let val = (2.0 * std::f32::consts::PI * 440.0 * t).sin();
            // Amplitude = 32767 * 0.8
            samples.push((val * 32767.0 * 0.8) as i16);
        }

        let wav_bytes = build_synthetic_wav(&samples, sample_rate, 1);
        let cursor = Cursor::new(wav_bytes);

        let data = extract_waveform_from_reader(cursor, 100).expect("Waveform extraction failed");

        assert_eq!(data.peaks.len(), 100);
        assert_eq!(data.rms.len(), 100);
        assert_eq!(data.sample_rate, 48000);
        assert_eq!(data.channels, 1);
        assert_eq!(data.total_samples, 48000);
        assert!((data.duration_seconds - 1.0).abs() < 1e-4);

        // Sine wave with amplitude 0.8: Peak should be ~0.8, RMS should be ~0.8 / sqrt(2) ≈ 0.565
        for &peak in &data.peaks {
            assert!((peak - 0.8).abs() < 0.05, "Expected peak ~0.8, got {peak}");
        }
        for &r in &data.rms {
            assert!((r - 0.565).abs() < 0.05, "Expected RMS ~0.565, got {r}");
        }
    }
}
