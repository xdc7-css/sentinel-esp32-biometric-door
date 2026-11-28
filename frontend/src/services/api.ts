import {
  AccessLogItem,
  AuthSessionStart,
  EnrollmentSession,
  HardwareStatus,
  PublicPolicy,
  SystemSettings,
  SystemStats,
  User,
  VerificationResult,
} from '../types';

const BASE_URL = '';

export async function fetchApi<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const res = await fetch(`${BASE_URL}${endpoint}`, options);
  if (!res.ok) {
    let errorDetail = res.statusText;
    try {
      const errJson = await res.json();
      errorDetail = errJson.detail || errJson.message || JSON.stringify(errJson);
    } catch {
      // ignore
    }
    throw new Error(errorDetail);
  }
  return res.json();
}

// --- Multimodal Authentication ---
export async function getPublicPolicy(): Promise<PublicPolicy> {
  return fetchApi<PublicPolicy>('/api/system/public-policy');
}

export async function startAuthSession(): Promise<AuthSessionStart> {
  return fetchApi<AuthSessionStart>('/api/auth/session/start', {
    method: 'POST',
  });
}

export async function verifyFaceAccess(
  frames: Blob[],
  sessionId?: string
): Promise<VerificationResult> {
  const formData = new FormData();
  frames.forEach((blob, idx) => {
    formData.append('frames', blob, `frame_${idx + 1}.jpg`);
  });
  if (sessionId) {
    formData.append('session_id', sessionId);
  }
  return fetchApi<VerificationResult>('/api/auth/verify-face', {
    method: 'POST',
    body: formData,
  });
}

export async function verifyVoiceAccess(
  audioBlob: Blob,
  sessionId?: string
): Promise<VerificationResult> {
  const formData = new FormData();
  formData.append('audio_file', audioBlob, 'access_attempt.wav');
  if (sessionId) {
    formData.append('session_id', sessionId);
  }
  return fetchApi<VerificationResult>('/api/auth/verify-voice', {
    method: 'POST',
    body: formData,
  });
}

// --- Biometric Enrollment ---
export async function startEnrollmentSession(
  fullName: string,
  studentId: string,
  targetSamples: number = 10,
  replaceExisting: boolean = false
): Promise<EnrollmentSession> {
  return fetchApi<EnrollmentSession>('/api/enrollment/start', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      full_name: fullName,
      student_id: studentId,
      target_samples: targetSamples,
      replace_existing: replaceExisting,
    }),
  });
}

export async function getEnrollmentSession(sessionId: string): Promise<EnrollmentSession> {
  return fetchApi<EnrollmentSession>(`/api/enrollment/${sessionId}`);
}

export async function uploadEnrollmentPhoto(
  sessionId: string,
  photoFile: File
): Promise<{ success: boolean; message: string }> {
  const formData = new FormData();
  formData.append('photo', photoFile);
  return fetchApi(`/api/enrollment/${sessionId}/photo`, {
    method: 'POST',
    body: formData,
  });
}

export async function attachEnrollmentFaceFrames(
  sessionId: string,
  frames: Blob[]
): Promise<{ success: boolean; message: string; face_sample_count: number; consistency: number }> {
  const formData = new FormData();
  frames.forEach((b, idx) => formData.append('frames', b, `enroll_face_${idx + 1}.jpg`));
  return fetchApi(`/api/enrollment/${sessionId}/face-frames`, {
    method: 'POST',
    body: formData,
  });
}

export async function enrollFaceOnlyUser(
  fullName: string,
  studentId: string,
  frames: Blob[],
  replaceExisting: boolean = false,
  photoFile?: File | null
): Promise<{ success: boolean; user: User; mean_consistency: number; message: string }> {
  const formData = new FormData();
  formData.append('full_name', fullName);
  formData.append('student_id', studentId);
  formData.append('replace_existing', String(replaceExisting));
  frames.forEach((b, idx) => formData.append('frames', b, `face_only_${idx + 1}.jpg`));
  if (photoFile) {
    formData.append('photo', photoFile);
  }
  return fetchApi('/api/enrollment/face-only', {
    method: 'POST',
    body: formData,
  });
}

export async function uploadEnrollmentSample(
  sessionId: string,
  slotIndex: number,
  audioBlob: Blob
): Promise<{ success: boolean; message: string; sample: any; valid_count: number; is_ready_to_finalize: boolean }> {
  const formData = new FormData();
  formData.append('audio_file', audioBlob, `sample_${slotIndex}.wav`);
  return fetchApi(`/api/enrollment/${sessionId}/sample/${slotIndex}`, {
    method: 'POST',
    body: formData,
  });
}

export async function deleteEnrollmentSample(
  sessionId: string,
  slotIndex: number
): Promise<{ success: boolean; message: string }> {
  return fetchApi(`/api/enrollment/${sessionId}/sample/${slotIndex}`, {
    method: 'DELETE',
  });
}

export async function finalizeEnrollment(
  sessionId: string
): Promise<{ success: boolean; user: User; mean_consistency: number; message: string }> {
  return fetchApi(`/api/enrollment/${sessionId}/finalize`, {
    method: 'POST',
  });
}

// --- User Management ---
export async function listUsers(search?: string): Promise<User[]> {
  const query = search ? `?search=${encodeURIComponent(search)}` : '';
  return fetchApi<User[]>(`/api/users${query}`);
}

export async function toggleUserStatus(userId: string, newStatus: 'ACTIVE' | 'DISABLED'): Promise<User> {
  return fetchApi<User>(`/api/users/${userId}/status`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ status: newStatus }),
  });
}

export async function deleteUser(userId: string): Promise<{ success: boolean; message: string }> {
  return fetchApi(`/api/users/${userId}`, {
    method: 'DELETE',
  });
}

export async function enrollUserFace(
  userId: string,
  frames: Blob[],
  requireLiveness: boolean = false
): Promise<{ success: boolean; message: string; consistency: number; sample_count: number; user: User }> {
  const formData = new FormData();
  frames.forEach((b, idx) => formData.append('frames', b, `user_face_${idx + 1}.jpg`));
  formData.append('require_liveness', String(requireLiveness));
  return fetchApi(`/api/users/${userId}/face-enroll`, {
    method: 'POST',
    body: formData,
  });
}

export async function deleteUserFace(userId: string): Promise<User> {
  return fetchApi<User>(`/api/users/${userId}/face`, {
    method: 'DELETE',
  });
}

export async function deleteUserVoice(userId: string): Promise<User> {
  return fetchApi<User>(`/api/users/${userId}/voice`, {
    method: 'DELETE',
  });
}

export async function updateUserPhoto(
  userId: string,
  photoFile: File
): Promise<{ success: boolean; photo_url: string; message: string }> {
  const formData = new FormData();
  formData.append('photo', photoFile);
  return fetchApi(`/api/users/${userId}/photo`, {
    method: 'POST',
    body: formData,
  });
}

// --- Hardware Control ---
export async function getHardwareStatus(): Promise<HardwareStatus> {
  return fetchApi<HardwareStatus>('/api/hardware/status');
}

export async function sendHardwareCommand(
  command: 'OPEN' | 'CLOSE' | 'UNLOCK' | 'LOCK' | 'PING' | 'STATUS' | 'TEST'
): Promise<{ success: boolean; message: string; door_state: string }> {
  return fetchApi('/api/hardware/command', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ command }),
  });
}

export async function connectHardware(port: string = 'AUTO'): Promise<{ success: boolean; message: string }> {
  return fetchApi(`/api/hardware/connect?port=${encodeURIComponent(port)}`, {
    method: 'POST',
  });
}

export async function disconnectHardware(): Promise<{ success: boolean; message: string }> {
  return fetchApi('/api/hardware/disconnect', {
    method: 'POST',
  });
}

// --- Access Logs & Analytics ---
export async function getAccessLogs(
  params: { decision?: string; category?: string; search?: string; limit?: number } = {}
): Promise<{ total: number; logs: AccessLogItem[] }> {
  const query = new URLSearchParams();
  if (params.decision) query.append('decision', params.decision);
  if (params.category) query.append('category', params.category);
  if (params.search) query.append('search', params.search);
  if (params.limit) query.append('limit', String(params.limit));
  return fetchApi(`/api/logs?${query.toString()}`);
}

// --- System & Settings ---
export async function getSystemStats(): Promise<SystemStats> {
  return fetchApi<SystemStats>('/api/system/stats');
}

export async function getSystemSettings(): Promise<SystemSettings> {
  return fetchApi<SystemSettings>('/api/system/settings');
}

export async function verifyAdminPin(
  pin: string
): Promise<{ verified: boolean; admin_pin_enabled: boolean }> {
  return fetchApi('/api/system/verify-admin-pin', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pin }),
  });
}

export async function updateSystemSettings(
  settings: SystemSettings,
  adminPin?: string
): Promise<SystemSettings> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (adminPin) {
    headers['X-Admin-Pin'] = adminPin;
  }
  return fetchApi<SystemSettings>('/api/system/settings', {
    method: 'PUT',
    headers,
    body: JSON.stringify({ ...settings, admin_pin: adminPin || settings.admin_pin }),
  });
}
