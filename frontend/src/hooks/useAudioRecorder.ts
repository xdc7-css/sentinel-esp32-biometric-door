import { useState, useRef, useCallback, useEffect } from 'react';

// Utility to encode raw float32 PCM samples into a standard 16-bit PCM WAV Blob
function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const view = new DataView(buffer);

  // RIFF identifier
  writeString(view, 0, 'RIFF');
  // file length
  view.setUint32(4, 36 + samples.length * 2, true);
  // RIFF type
  writeString(view, 8, 'WAVE');
  // format chunk identifier
  writeString(view, 12, 'fmt ');
  // format chunk length
  view.setUint32(16, 16, true);
  // sample format (raw PCM = 1)
  view.setUint16(20, 1, true);
  // channel count (1 = mono)
  view.setUint16(22, 1, true);
  // sample rate
  view.setUint32(24, sampleRate, true);
  // byte rate (sampleRate * 1 channel * 2 bytes/sample)
  view.setUint32(28, sampleRate * 2, true);
  // block align (channel count * bytes per sample)
  view.setUint16(32, 2, true);
  // bits per sample (16-bit)
  view.setUint16(34, 16, true);
  // data chunk identifier
  writeString(view, 36, 'data');
  // data chunk length
  view.setUint32(40, samples.length * 2, true);

  // Write PCM samples
  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }

  return new Blob([view], { type: 'audio/wav' });
}

function writeString(view: DataView, offset: number, string: string) {
  for (let i = 0; i < string.length; i++) {
    view.setUint8(offset + i, string.charCodeAt(i));
  }
}

export function useAudioRecorder() {
  const [isRecording, setIsRecording] = useState<boolean>(false);
  const [audioLevel, setAudioLevel] = useState<number>(0);
  const [countdown, setCountdown] = useState<number>(0);
  const [hasPermission, setHasPermission] = useState<boolean | null>(null);
  const [permissionError, setPermissionError] = useState<string | null>(null);

  const audioContextRef = useRef<AudioContext | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const processorRef = useRef<ScriptProcessorNode | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const samplesRef = useRef<Float32Array[]>([]);
  const animationFrameRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);

  // Check microphone permissions
  const requestPermission = useCallback(async (): Promise<boolean> => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 16000,
          echoCancellation: true,
          noiseSuppression: false,
          autoGainControl: true,
        },
      });
      // Permission granted, close stream for now
      stream.getTracks().forEach((t) => t.stop());
      setHasPermission(true);
      setPermissionError(null);
      return true;
    } catch (err: any) {
      setHasPermission(false);
      setPermissionError(err.message || 'Microphone access denied.');
      return false;
    }
  }, []);

  const startRecording = useCallback(
    async (durationSec: number = 3.0): Promise<Blob> => {
      // Clean up previous
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
      }
      samplesRef.current = [];
      setCountdown(durationSec);
      setIsRecording(true);

      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 16000,
          echoCancellation: false,
          noiseSuppression: false,
        },
      });
      streamRef.current = stream;
      setHasPermission(true);

      // Web Audio setup
      const audioCtx = new (window.AudioContext || (window as any).webkitAudioContext)({
        sampleRate: 16000,
      });
      audioContextRef.current = audioCtx;

      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 256;
      analyserRef.current = analyser;

      // ScriptProcessor for collecting PCM float samples
      const bufferSize = 2048;
      const processor = audioCtx.createScriptProcessor(bufferSize, 1, 1);
      processorRef.current = processor;

      processor.onaudioprocess = (e) => {
        const inputData = e.inputBuffer.getChannelData(0);
        // Copy chunk
        samplesRef.current.push(new Float32Array(inputData));
      };

      source.connect(analyser);
      analyser.connect(processor);
      processor.connect(audioCtx.destination);

      // VU Meter animation
      const updateLevel = () => {
        if (!analyserRef.current) return;
        const dataArray = new Uint8Array(analyserRef.current.frequencyBinCount);
        analyserRef.current.getByteTimeDomainData(dataArray);

        let sumSquares = 0.0;
        for (let i = 0; i < dataArray.length; i++) {
          const norm = (dataArray[i] - 128) / 128;
          sumSquares += norm * norm;
        }
        const rms = Math.sqrt(sumSquares / dataArray.length);
        setAudioLevel(Math.min(1.0, rms * 4.5)); // Boost for visual feedback

        animationFrameRef.current = requestAnimationFrame(updateLevel);
      };
      updateLevel();

      // Countdown timer
      let remaining = durationSec;
      const interval = window.setInterval(() => {
        remaining = Math.max(0, +(remaining - 0.1).toFixed(1));
        setCountdown(remaining);
      }, 100);
      timerRef.current = interval;

      // Return promise that resolves when recording finishes
      return new Promise<Blob>((resolve) => {
        window.setTimeout(() => {
          // Stop recording
          if (timerRef.current) clearInterval(timerRef.current);
          if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);

          setIsRecording(false);
          setAudioLevel(0);
          setCountdown(0);

          // Disconnect audio nodes
          if (processorRef.current) processorRef.current.disconnect();
          if (analyserRef.current) analyserRef.current.disconnect();
          if (streamRef.current) streamRef.current.getTracks().forEach((t) => t.stop());
          if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
            audioContextRef.current.close();
          }

          // Concatenate all float32 chunks
          const totalLength = samplesRef.current.reduce((acc, c) => acc + c.length, 0);
          const fullAudio = new Float32Array(totalLength);
          let offset = 0;
          for (const chunk of samplesRef.current) {
            fullAudio.set(chunk, offset);
            offset += chunk.length;
          }

          // Encode into standard PCM WAV
          const wavBlob = encodeWav(fullAudio, 16000);
          resolve(wavBlob);
        }, durationSec * 1000);
      });
    },
    []
  );

  const stopEarly = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    if (animationFrameRef.current) cancelAnimationFrame(animationFrameRef.current);
    if (processorRef.current) processorRef.current.disconnect();
    if (streamRef.current) streamRef.current.getTracks().forEach((t) => t.stop());
    setIsRecording(false);
    setAudioLevel(0);
    setCountdown(0);
  }, []);

  useEffect(() => {
    return () => {
      stopEarly();
    };
  }, [stopEarly]);

  return {
    isRecording,
    audioLevel,
    countdown,
    hasPermission,
    permissionError,
    requestPermission,
    startRecording,
    stopEarly,
  };
}
