import React, { useState, useEffect } from 'react';
import {
  Save,
  CheckCircle2,
  Sliders,
  Shield,
  ScanFace,
  Lock,
  Unlock,
  AlertTriangle,
} from 'lucide-react';
import {
  getPublicPolicy,
  getSystemSettings,
  updateSystemSettings,
  verifyAdminPin,
} from '../services/api';
import { AuthMode, PublicPolicy, SystemSettings } from '../types';

interface DeviceItem {
  deviceId: string;
  label: string;
  kind: string;
}

export const SettingsPage: React.FC = () => {
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [policyInfo, setPolicyInfo] = useState<PublicPolicy | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [feedback, setFeedback] = useState<{ type: 'ok' | 'err'; text: string } | null>(null);
  const [isSaving, setIsSaving] = useState<boolean>(false);

  // Admin PIN Unlock state
  const [pinLocked, setPinLocked] = useState<boolean>(false);
  const [enteredPin, setEnteredPin] = useState<string>('');
  const [unlockedPin, setUnlockedPin] = useState<string>('');
  const [newAdminPin, setNewAdminPin] = useState<string>('');

  // Device lists
  const [cameras, setCameras] = useState<DeviceItem[]>([]);
  const [mics, setMics] = useState<DeviceItem[]>([]);

  useEffect(() => {
    const load = async () => {
      try {
        setLoading(true);
        const [data, pol] = await Promise.all([getSystemSettings(), getPublicPolicy()]);
        setSettings(data);
        setPolicyInfo(pol);
        setPinLocked(Boolean(data.admin_pin_enabled));
      } catch {
        // ignore
      } finally {
        setLoading(false);
      }
    };
    load();

    if (navigator.mediaDevices?.enumerateDevices) {
      navigator.mediaDevices
        .enumerateDevices()
        .then((list) => {
          setCameras(
            list
              .filter((d) => d.kind === 'videoinput')
              .map((d, i) => ({
                deviceId: d.deviceId || `cam_${i}`,
                label: d.label || `Camera Device ${i + 1}`,
                kind: d.kind,
              }))
          );
          setMics(
            list
              .filter((d) => d.kind === 'audioinput')
              .map((d, i) => ({
                deviceId: d.deviceId || `mic_${i}`,
                label: d.label || `Microphone Device ${i + 1}`,
                kind: d.kind,
              }))
          );
        })
        .catch(() => {});
    }
  }, []);

  const handleUnlockPin = async () => {
    setFeedback(null);
    try {
      const res = await verifyAdminPin(enteredPin);
      if (res.verified) {
        setPinLocked(false);
        setUnlockedPin(enteredPin);
        setEnteredPin('');
        setFeedback({ type: 'ok', text: 'Admin PIN verified. Settings unlocked.' });
      } else {
        setFeedback({ type: 'err', text: 'Incorrect Admin PIN.' });
      }
    } catch (err: any) {
      setFeedback({ type: 'err', text: err.message });
    }
  };

  const handleSave = async () => {
    if (!settings) return;
    setIsSaving(true);
    setFeedback(null);
    try {
      const payload: SystemSettings = {
        ...settings,
        new_admin_pin: newAdminPin.trim() ? newAdminPin.trim() : undefined,
      };
      const updated = await updateSystemSettings(payload, unlockedPin || undefined);
      setSettings(updated);
      const pol = await getPublicPolicy();
      setPolicyInfo(pol);
      if (newAdminPin.trim()) {
        setUnlockedPin(newAdminPin.trim());
        setNewAdminPin('');
      }
      setPinLocked(false);
      setFeedback({
        type: 'ok',
        text: `Configuration saved. Active Policy: ${updated.auth_mode}.`,
      });
    } catch (err: any) {
      setFeedback({ type: 'err', text: `Error saving settings: ${err.message}` });
    } finally {
      setIsSaving(false);
    }
  };

  if (loading || !settings) {
    return <div className="text-center py-12 text-[#929BA7] text-xs">Loading settings...</div>;
  }

  const modeOptions: { id: AuthMode; title: string; desc: string }[] = [
    {
      id: 'FACE_ONLY',
      title: 'Face Recognition Only',
      desc: 'Requires live webcam face recognition + anti-spoofing liveness check.',
    },
    {
      id: 'VOICE_ONLY',
      title: 'Voice Recognition Only',
      desc: 'Requires spoken challenge phrase + speaker voiceprint + anti-replay.',
    },
    {
      id: 'DUAL',
      title: 'Dual Biometric (Voice + Face)',
      desc: 'Requires Step 1: Voice + Challenge Phrase, then Step 2: Face + Liveness for the SAME user ID.',
    },
  ];

  return (
    <div className="max-w-4xl space-y-6">
      <div className="pb-4 border-b border-white/[0.055] flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-[#F2F3F5]">Security & Policy Settings</h2>
          <p className="text-xs text-[#929BA7] mt-0.5">
            Server-enforced authentication policy, liveness thresholds, challenge phrase, and ESP32 lock parameters
          </p>
        </div>

        <span
          className={`inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-lg text-[11px] font-mono border ${
            settings.admin_pin_enabled
              ? 'bg-[#F59E0B]/10 border-[#F59E0B]/30 text-[#F59E0B]'
              : 'bg-[#11151B] border-white/[0.06] text-[#929BA7]'
          }`}
        >
          {pinLocked ? <Lock className="w-3.5 h-3.5" /> : <Unlock className="w-3.5 h-3.5" />}
          <span>{pinLocked ? 'PIN LOCKED' : settings.admin_pin_enabled ? 'PIN UNLOCKED' : 'PIN OFF'}</span>
        </span>
      </div>

      {/* Admin PIN Gate */}
      {pinLocked && (
        <div className="bg-[#11151B] border border-[#F59E0B]/35 rounded-xl p-5 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="text-sm font-medium text-[#F2F3F5]">Administrator Confirmation Required</div>
            <div className="text-xs text-[#929BA7]">
              Enter the Admin PIN to unlock authentication policy and security threshold modifications.
            </div>
          </div>
          <div className="flex items-center space-x-2">
            <input
              type="password"
              value={enteredPin}
              onChange={(e) => setEnteredPin(e.target.value)}
              placeholder="Enter Admin PIN"
              className="bg-[#090B0F] border border-white/[0.08] rounded-lg px-3.5 py-2 text-xs font-mono text-[#F2F3F5] focus:outline-none focus:border-[#F59E0B]"
            />
            <button
              onClick={handleUnlockPin}
              className="px-4 py-2 rounded-lg text-xs font-semibold bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F] cursor-pointer"
            >
              Unlock
            </button>
          </div>
        </div>
      )}

      {feedback && (
        <div
          className={`px-4 py-3 rounded-xl text-xs flex items-center space-x-2 border ${
            feedback.type === 'ok'
              ? 'bg-[#27C78B]/10 border-[#27C78B]/30 text-[#27C78B]'
              : 'bg-[#F04452]/10 border-[#F04452]/30 text-[#F04452]'
          }`}
        >
          {feedback.type === 'ok' ? (
            <CheckCircle2 className="w-4 h-4 shrink-0" />
          ) : (
            <AlertTriangle className="w-4 h-4 shrink-0" />
          )}
          <span>{feedback.text}</span>
        </div>
      )}

      <div className={`space-y-6 ${pinLocked ? 'opacity-50 pointer-events-none select-none' : ''}`}>
        {/* 1. Authentication Policy Mode */}
        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-6 space-y-5">
          <div className="flex items-center justify-between pb-3 border-b border-white/[0.055]">
            <div className="flex items-center space-x-2">
              <Shield className="w-4 h-4 text-[#F59E0B]" />
              <h3 className="text-sm font-medium text-[#F2F3F5]">Authentication Policy Mode</h3>
            </div>
            <span className="text-[11px] font-mono text-[#929BA7]">
              CV Engine:{' '}
              <span className={policyInfo?.face_engine_available ? 'text-[#27C78B]' : 'text-[#F04452]'}>
                {policyInfo?.face_engine_available ? 'READY' : 'UNAVAILABLE'}
              </span>
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
            {modeOptions.map((opt) => {
              const selected = settings.auth_mode === opt.id;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setSettings({ ...settings, auth_mode: opt.id })}
                  className={`text-left p-4 rounded-xl border transition-colors cursor-pointer ${
                    selected
                      ? 'bg-[#1C232D] border-[#F59E0B] text-[#F2F3F5]'
                      : 'bg-[#090B0F] border-white/[0.06] text-[#929BA7] hover:border-white/[0.14]'
                  }`}
                >
                  <div className="text-xs font-semibold text-[#F2F3F5] flex items-center justify-between">
                    <span>{opt.title}</span>
                    {selected && <span className="w-2 h-2 rounded-full bg-[#F59E0B]" />}
                  </div>
                  <p className="text-[11px] text-[#929BA7] mt-1.5 leading-relaxed">{opt.desc}</p>
                </button>
              );
            })}
          </div>

          {policyInfo?.liveness_limitations_notice && (
            <div className="text-[11px] text-[#929BA7] bg-[#090B0F] border border-white/[0.055] rounded-lg px-3.5 py-2.5">
              <span className="font-mono text-[#FFB84D]">Hardware Disclosure: </span>
              {policyInfo.liveness_limitations_notice}
            </div>
          )}
        </div>

        {/* 2. Facial Recognition & Anti-Spoofing */}
        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-6 space-y-5">
          <div className="flex items-center space-x-2 pb-3 border-b border-white/[0.055]">
            <ScanFace className="w-4 h-4 text-[#F59E0B]" />
            <h3 className="text-sm font-medium text-[#F2F3F5]">Facial Recognition & Anti-Spoofing</h3>
          </div>

          <div className="space-y-5">
            <div>
              <div className="flex justify-between text-xs mb-2">
                <span className="text-[#F2F3F5] font-medium">
                  Face Similarity Threshold (SFace Cosine)
                </span>
                <span className="font-mono text-[#F59E0B] font-semibold">
                  {(settings.face_similarity_threshold * 100).toFixed(0)}%
                </span>
              </div>
              <input
                type="range"
                min="0.20"
                max="0.90"
                step="0.01"
                value={settings.face_similarity_threshold}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    face_similarity_threshold: parseFloat(e.target.value),
                  })
                }
                className="w-full accent-[#F59E0B] cursor-pointer"
              />
              <p className="text-xs text-[#626D79] mt-1">
                Range: 20% – 90% (default 42% for 128-dim SFace).
              </p>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-center">
              <label className="flex items-center justify-between p-3.5 rounded-lg bg-[#090B0F] border border-white/[0.06] cursor-pointer">
                <div>
                  <div className="text-xs font-medium text-[#F2F3F5]">Require Live Anti-Spoofing</div>
                  <div className="text-[11px] text-[#626D79]">
                    Reject static images, printed photos, and screen glare
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={settings.liveness_required}
                  onChange={(e) => setSettings({ ...settings, liveness_required: e.target.checked })}
                  className="accent-[#F59E0B] w-4 h-4"
                />
              </label>

              <div>
                <label className="block text-xs text-[#929BA7] mb-1.5">Liveness Strictness</label>
                <select
                  value={settings.liveness_challenge_mode}
                  onChange={(e) =>
                    setSettings({ ...settings, liveness_challenge_mode: e.target.value })
                  }
                  className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] focus:outline-none focus:border-[#F59E0B]"
                >
                  <option value="PASSIVE_AND_MOTION">Passive Texture + 3D Depth + Motion</option>
                  <option value="BLINK_OR_HEAD_TURN">Strict Active Blink / Head Turn Challenge</option>
                  <option value="PASSIVE_ONLY">Passive 3D Landmarks & Screen PAD Only</option>
                </select>
              </div>
            </div>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Preferred Webcam Device</label>
              <select
                value={settings.preferred_camera_id}
                onChange={(e) => setSettings({ ...settings, preferred_camera_id: e.target.value })}
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] focus:outline-none focus:border-[#F59E0B]"
              >
                <option value="default">System Default Webcam</option>
                {cameras.map((c) => (
                  <option key={c.deviceId} value={c.deviceId}>
                    {c.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* 3. Voice Biometric Thresholds & Challenge Phrase */}
        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-6 space-y-6">
          <div className="flex items-center space-x-2 pb-3 border-b border-white/[0.055]">
            <Sliders className="w-4 h-4 text-[#F59E0B]" />
            <h3 className="text-sm font-medium text-[#F2F3F5]">Voice Biometrics & Challenge Phrase</h3>
          </div>

          <div className="space-y-5">
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-center">
              <div>
                <label className="block text-xs text-[#929BA7] mb-1.5">Voice Challenge Phrase</label>
                <input
                  type="text"
                  value={settings.voice_challenge_phrase}
                  onChange={(e) =>
                    setSettings({ ...settings, voice_challenge_phrase: e.target.value })
                  }
                  placeholder="OPEN THE DOOR"
                  className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono uppercase focus:outline-none focus:border-[#F59E0B]"
                />
              </div>

              <label className="flex items-center justify-between p-3.5 rounded-lg bg-[#090B0F] border border-white/[0.06] cursor-pointer mt-2 sm:mt-4">
                <div>
                  <div className="text-xs font-medium text-[#F2F3F5]">Voice Anti-Replay Guard</div>
                  <div className="text-[11px] text-[#626D79]">
                    Block repeated recordings and acoustic playback clipping
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={settings.voice_anti_replay_enabled}
                  onChange={(e) =>
                    setSettings({ ...settings, voice_anti_replay_enabled: e.target.checked })
                  }
                  className="accent-[#F59E0B] w-4 h-4"
                />
              </label>
            </div>

            <div>
              <div className="flex justify-between text-xs mb-2">
                <span className="text-[#F2F3F5] font-medium">Speaker Verification Threshold (θ)</span>
                <span className="font-mono text-[#F59E0B] font-semibold">
                  {(settings.similarity_threshold * 100).toFixed(0)}%
                </span>
              </div>
              <input
                type="range"
                min="0.20"
                max="0.95"
                step="0.01"
                value={settings.similarity_threshold}
                onChange={(e) =>
                  setSettings({ ...settings, similarity_threshold: parseFloat(e.target.value) })
                }
                className="w-full accent-[#F59E0B] cursor-pointer"
              />
              <p className="text-xs text-[#626D79] mt-1">
                Range: 20% – 95% (default 70%). Higher values enforce stricter matching.
              </p>
            </div>

            <div>
              <div className="flex justify-between text-xs mb-2">
                <span className="text-[#F2F3F5] font-medium">
                  Command Recognition Confidence ("{settings.voice_challenge_phrase}")
                </span>
                <span className="font-mono text-[#FFB84D] font-semibold">
                  {(settings.confidence_threshold * 100).toFixed(0)}%
                </span>
              </div>
              <input
                type="range"
                min="0.40"
                max="0.95"
                step="0.01"
                value={settings.confidence_threshold}
                onChange={(e) =>
                  setSettings({ ...settings, confidence_threshold: parseFloat(e.target.value) })
                }
                className="w-full accent-[#F59E0B] cursor-pointer"
              />
            </div>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Preferred Microphone</label>
              <select
                value={settings.preferred_mic_id}
                onChange={(e) => setSettings({ ...settings, preferred_mic_id: e.target.value })}
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] focus:outline-none focus:border-[#F59E0B]"
              >
                <option value="default">System Default Microphone</option>
                {mics.map((m) => (
                  <option key={m.deviceId} value={m.deviceId}>
                    {m.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* 4. Lockout, Timeouts & Admin PIN Protection */}
        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-6 space-y-5">
          <div className="flex items-center space-x-2 pb-3 border-b border-white/[0.055]">
            <Lock className="w-4 h-4 text-[#F59E0B]" />
            <h3 className="text-sm font-medium text-[#F2F3F5]">Lockout Policy & Admin PIN</h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Max Failed Attempts</label>
              <input
                type="number"
                min="1"
                max="20"
                value={settings.max_attempts}
                onChange={(e) =>
                  setSettings({ ...settings, max_attempts: parseInt(e.target.value, 10) || 5 })
                }
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Lockout Duration (s)</label>
              <input
                type="number"
                min="5"
                max="3600"
                value={settings.lockout_duration_seconds}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    lockout_duration_seconds: parseInt(e.target.value, 10) || 30,
                  })
                }
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Dual Auth Timeout (s)</label>
              <input
                type="number"
                min="5"
                max="120"
                value={settings.auth_session_timeout_seconds}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    auth_session_timeout_seconds: parseInt(e.target.value, 10) || 25,
                  })
                }
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 items-center pt-2 border-t border-white/[0.055]">
            <label className="flex items-center justify-between p-3.5 rounded-lg bg-[#090B0F] border border-white/[0.06] cursor-pointer">
              <div>
                <div className="text-xs font-medium text-[#F2F3F5]">Enable Admin PIN Lock</div>
                <div className="text-[11px] text-[#626D79]">
                  Require Admin PIN before changing policy or thresholds
                </div>
              </div>
              <input
                type="checkbox"
                checked={settings.admin_pin_enabled}
                onChange={(e) =>
                  setSettings({ ...settings, admin_pin_enabled: e.target.checked })
                }
                className="accent-[#F59E0B] w-4 h-4"
              />
            </label>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">
                {settings.admin_pin_enabled ? 'Set / Change Admin PIN' : 'New Admin PIN (4+ chars)'}
              </label>
              <input
                type="password"
                value={newAdminPin}
                onChange={(e) => setNewAdminPin(e.target.value)}
                placeholder="Leave blank to keep unchanged"
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>
          </div>
        </div>

        {/* 5. Hardware Timing & Serial */}
        <div className="bg-[#11151B] border border-white/[0.055] rounded-xl p-6 space-y-5">
          <div className="flex items-center space-x-2 pb-3 border-b border-white/[0.055]">
            <Shield className="w-4 h-4 text-[#F59E0B]" />
            <h3 className="text-sm font-medium text-[#F2F3F5]">Hardware Timing & Serial</h3>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Auto-Relock (ms)</label>
              <input
                type="number"
                step="500"
                min="1000"
                max="30000"
                value={settings.auto_lock_duration_ms}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    auto_lock_duration_ms: parseInt(e.target.value, 10) || 5000,
                  })
                }
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">COM Port</label>
              <input
                type="text"
                value={settings.com_port}
                onChange={(e) => setSettings({ ...settings, com_port: e.target.value })}
                placeholder="AUTO or COM9"
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Locked Angle (deg)</label>
              <input
                type="number"
                min="0"
                max="45"
                value={settings.servo_locked_angle}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    servo_locked_angle: parseInt(e.target.value, 10) || 10,
                  })
                }
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>

            <div>
              <label className="block text-xs text-[#929BA7] mb-1.5">Unlocked Angle (deg)</label>
              <input
                type="number"
                min="60"
                max="180"
                value={settings.servo_unlocked_angle}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    servo_unlocked_angle: parseInt(e.target.value, 10) || 90,
                  })
                }
                className="w-full bg-[#090B0F] border border-white/[0.07] rounded-lg px-3.5 py-2 text-xs text-[#F2F3F5] font-mono focus:outline-none focus:border-[#F59E0B]"
              />
            </div>
          </div>
        </div>
      </div>

      <button
        onClick={handleSave}
        disabled={isSaving || pinLocked}
        className="inline-flex items-center space-x-2 px-5 py-2.5 rounded-lg text-xs font-semibold bg-[#F59E0B] hover:bg-[#FF8A26] disabled:opacity-40 text-[#090B0F] cursor-pointer transition-colors"
      >
        <Save className="w-4 h-4" />
        <span>{isSaving ? 'Saving...' : 'Save Configuration'}</span>
      </button>
    </div>
  );
};
