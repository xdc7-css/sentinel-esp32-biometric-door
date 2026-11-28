import { useCallback, useEffect, useRef, useState } from 'react';

export type CameraStatus = 'idle' | 'initializing' | 'ready' | 'denied' | 'error';

export interface MediaDeviceOption {
  deviceId: string;
  label: string;
  kind: 'videoinput' | 'audioinput';
}

export function useCamera(preferredDeviceId?: string) {
  const videoNodeRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const isStartingRef = useRef<boolean>(false);

  const [status, setStatus] = useState<CameraStatus>('idle');
  const [error, setError] = useState<string | null>(null);
  const [stream, setStream] = useState<MediaStream | null>(null);
  const [devices, setDevices] = useState<MediaDeviceOption[]>([]);

  const isStreamLive = useCallback((): boolean => {
    const s = streamRef.current;
    if (!s || !s.active) return false;
    const tracks = s.getVideoTracks();
    return tracks.length > 0 && tracks.some((t) => t.readyState === 'live' && t.enabled);
  }, []);

  const refreshDevices = useCallback(async () => {
    try {
      if (!navigator.mediaDevices?.enumerateDevices) return;
      const list = await navigator.mediaDevices.enumerateDevices();
      const mapped: MediaDeviceOption[] = list
        .filter((d) => d.kind === 'videoinput' || d.kind === 'audioinput')
        .map((d, idx) => ({
          deviceId: d.deviceId || 'default',
          label:
            d.label ||
            (d.kind === 'videoinput' ? `Camera ${idx + 1}` : `Microphone ${idx + 1}`),
          kind: d.kind as 'videoinput' | 'audioinput',
        }));
      setDevices(mapped);
    } catch {
      // Ignore permission-gated enumeration errors until granted
    }
  }, []);

  const stopCamera = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => {
        try {
          t.stop();
        } catch {
          // ignore
        }
      });
      streamRef.current = null;
    }
    if (videoNodeRef.current) {
      videoNodeRef.current.srcObject = null;
    }
    setStream(null);
    setStatus('idle');
  }, []);

  // Callback ref: guarantees ANY newly mounted or re-mounted <video> element receives the active stream
  const videoRef = useCallback((node: HTMLVideoElement | null) => {
    videoNodeRef.current = node;
    if (node && streamRef.current && streamRef.current.active) {
      if (node.srcObject !== streamRef.current) {
        node.srcObject = streamRef.current;
      }
      node.muted = true;
      node.playsInline = true;
      node.play().catch(() => {});
    }
  }, []);

  const startCamera = useCallback(
    async (overrideDeviceId?: string): Promise<boolean> => {
      if (!navigator.mediaDevices?.getUserMedia) {
        setStatus('error');
        setError('Webcam API (getUserMedia) is unavailable in this browser.');
        return false;
      }
      if (isStartingRef.current) {
        return isStreamLive();
      }
      isStartingRef.current = true;

      try {
        stopCamera();
        setStatus('initializing');
        setError(null);

        const chosenId = overrideDeviceId || preferredDeviceId;
        const videoConstraint: MediaTrackConstraints | boolean =
          chosenId && chosenId !== 'default'
            ? { deviceId: { ideal: chosenId }, width: { ideal: 640 }, height: { ideal: 480 } }
            : { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' };

        let mediaStream: MediaStream | null = null;
        try {
          mediaStream = await navigator.mediaDevices.getUserMedia({
            video: videoConstraint,
            audio: false,
          });
        } catch (firstErr: any) {
          // Brief retry if another component just released the hardware device
          if (firstErr?.name === 'NotReadableError' || firstErr?.name === 'AbortError') {
            await new Promise((r) => setTimeout(r, 350));
            mediaStream = await navigator.mediaDevices.getUserMedia({
              video: videoConstraint,
              audio: false,
            });
          } else {
            throw firstErr;
          }
        }

        // Handle unexpected browser/OS camera track termination
        mediaStream.getVideoTracks().forEach((track) => {
          track.onended = () => {
            streamRef.current = null;
            setStream(null);
            setStatus('idle');
          };
        });

        streamRef.current = mediaStream;
        setStream(mediaStream);

        if (videoNodeRef.current) {
          videoNodeRef.current.srcObject = mediaStream;
          videoNodeRef.current.muted = true;
          videoNodeRef.current.playsInline = true;
          try {
            await videoNodeRef.current.play();
          } catch {
            // Autoplay promise handled cleanly on mount
          }
        }

        setStatus('ready');
        await refreshDevices();
        return true;
      } catch (err: any) {
        const name = err?.name || '';
        if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
          setStatus('denied');
          setError('Camera permission denied. Allow webcam access in browser settings.');
        } else if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
          setStatus('error');
          setError('No webcam hardware detected on this machine.');
        } else {
          setStatus('error');
          setError(err?.message || 'Unable to initialize camera stream.');
        }
        return false;
      } finally {
        isStartingRef.current = false;
      }
    },
    [preferredDeviceId, refreshDevices, stopCamera, isStreamLive]
  );

  // Also ensure srcObject stays attached whenever stream changes
  useEffect(() => {
    const node = videoNodeRef.current;
    if (node && stream && stream.active) {
      if (node.srcObject !== stream) {
        node.srcObject = stream;
      }
      node.play().catch(() => {});
    }
  }, [stream]);

  // Cleanup tracks on unmount
  useEffect(() => {
    return () => {
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => {
          try {
            t.stop();
          } catch {
            // ignore
          }
        });
        streamRef.current = null;
      }
    };
  }, []);

  /**
   * Ensures a live camera stream AND a mounted, decoded <video> element with valid dimensions.
   * Prevents "Could not capture enough live camera frames" after UI state transitions or remounts.
   */
  const ensureReadyStream = useCallback(
    async (overrideDeviceId?: string, timeoutMs: number = 3500): Promise<boolean> => {
      if (!isStreamLive()) {
        const ok = await startCamera(overrideDeviceId);
        if (!ok) return false;
      }

      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        const node = videoNodeRef.current;
        const activeStream = streamRef.current;
        if (node && activeStream && activeStream.active) {
          if (node.srcObject !== activeStream) {
            node.srcObject = activeStream;
            node.muted = true;
            node.playsInline = true;
            node.play().catch(() => {});
          } else if (node.paused) {
            node.play().catch(() => {});
          }
          if (node.readyState >= 2 && node.videoWidth > 0 && node.videoHeight > 0) {
            return true;
          }
        }
        await new Promise((r) => setTimeout(r, 60));
      }

      // Final recovery attempt if stream stalled silently
      const restarted = await startCamera(overrideDeviceId);
      if (!restarted) return false;

      const retryDeadline = Date.now() + 2000;
      while (Date.now() < retryDeadline) {
        const node = videoNodeRef.current;
        if (node && node.readyState >= 2 && node.videoWidth > 0 && node.videoHeight > 0) {
          return true;
        }
        await new Promise((r) => setTimeout(r, 60));
      }
      return false;
    },
    [isStreamLive, startCamera]
  );

  const captureFrameBlob = useCallback(async (quality: number = 0.88): Promise<Blob | null> => {
    const video = videoNodeRef.current;
    if (!video || video.readyState < 2 || video.videoWidth === 0 || video.videoHeight === 0) {
      return null;
    }

    const maxW = 720;
    const scale = video.videoWidth > maxW ? maxW / video.videoWidth : 1;
    const w = Math.max(160, Math.round(video.videoWidth * scale));
    const h = Math.max(120, Math.round(video.videoHeight * scale));

    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.drawImage(video, 0, 0, w, h);

    return new Promise((resolve) => {
      canvas.toBlob((blob) => resolve(blob), 'image/jpeg', quality);
    });
  }, []);

  const captureFrameBurst = useCallback(
    async (count: number = 5, intervalMs: number = 170): Promise<Blob[]> => {
      const ready = await ensureReadyStream();
      if (!ready) return [];

      const frames: Blob[] = [];
      for (let i = 0; i < count; i++) {
        let blob = await captureFrameBlob(0.88);
        if (!blob) {
          await new Promise((r) => setTimeout(r, 120));
          blob = await captureFrameBlob(0.88);
        }
        if (blob) {
          frames.push(blob);
        }
        if (i < count - 1) {
          await new Promise((r) => setTimeout(r, intervalMs));
        }
      }
      return frames;
    },
    [captureFrameBlob, ensureReadyStream]
  );

  return {
    videoRef,
    status,
    error,
    isActive: status === 'ready' && isStreamLive(),
    devices,
    startCamera,
    stopCamera,
    ensureReadyStream,
    refreshDevices,
    captureFrameBlob,
    captureFrameBurst,
  };
}
