export type AuthMode = 'FACE_ONLY' | 'VOICE_ONLY' | 'DUAL';

export interface User {
  user_id: string;
  full_name: string;
  student_id: string;
  status: 'ACTIVE' | 'DISABLED';
  sample_count: number;
  has_voice?: boolean;
  has_face?: boolean;
  face_sample_count?: number;
  face_enrolled_at?: string;
  photo_path?: string;
  photo_url?: string;
  enrolled_at: string;
  last_accessed_at?: string;
}

export interface SampleSlotInfo {
  slot_index: number;
  is_valid: boolean;
  status: 'PENDING' | 'RECORDED' | 'VALIDATED' | 'ERROR';
  duration_sec?: number;
  snr_db?: number;
  rms_energy?: number;
  asr_command?: string;
  asr_confidence?: number;
  error_message?: string;
  audio_url?: string;
  created_at?: string;
}

export interface EnrollmentSession {
  session_id: string;
  full_name: string;
  student_id: string;
  target_samples: number;
  collected_count: number;
  is_ready_to_finalize: boolean;
  samples: SampleSlotInfo[];
  photo_attached: boolean;
  face_attached?: boolean;
  face_sample_count?: number;
}

export interface AuthSessionStart {
  session_id: string;
  auth_mode: AuthMode;
  challenge_phrase: string;
  liveness_required: boolean;
  liveness_challenge_mode: string;
  expires_in_seconds: number;
}

export interface PublicPolicy {
  auth_mode: AuthMode;
  face_enabled: boolean;
  voice_enabled: boolean;
  liveness_required: boolean;
  liveness_challenge_mode: string;
  voice_anti_replay_enabled: boolean;
  voice_challenge_phrase: string;
  max_attempts: number;
  lockout_duration_seconds: number;
  auth_session_timeout_seconds: number;
  face_similarity_threshold: number;
  similarity_threshold: number;
  confidence_threshold: number;
  preferred_camera_id: string;
  preferred_mic_id: string;
  admin_pin_enabled: boolean;
  face_engine_available: boolean;
  liveness_engine_available: boolean;
  liveness_limitations_notice: string;
}

export interface VerificationResult {
  access_granted: boolean;
  granted?: boolean;
  auth_granted?: boolean;
  decision: 'GRANTED' | 'DENIED' | 'LOCKED_OUT' | 'FACE_STEP_VERIFIED' | 'VOICE_STEP_VERIFIED' | string;
  reason_code?: string;
  auth_mode?: AuthMode | string;
  session_id?: string;
  next_step?: string;
  speaker_name: string;
  student_id?: string;
  user_id?: string;
  photo_url?: string;
  recognized_command: string;
  command_confidence: number;
  asr_confidence?: number;
  similarity_score: number;
  similarity_threshold: number;
  threshold_used?: number;
  face_result?: string;
  voice_result?: string;
  liveness_status?: string;
  liveness_details?: Record<string, any>;
  command_sent?: boolean;
  hardware_ack?: string;
  hardware_acknowledged?: boolean;
  door_state: string;
  is_simulated?: boolean;
  lockout_remaining_seconds?: number;
  message: string;
  reason?: string;
  detail?: string;
  stage?: string;
}

export interface HardwareStatus {
  connected: boolean;
  is_mock: boolean;
  com_port: string;
  baud_rate: number;
  door_state: 'LOCKED' | 'UNLOCKED' | 'OPENING' | 'CLOSING' | 'DISCONNECTED';
  auto_lock_countdown?: number;
  lockout_active: boolean;
  lockout_remaining_seconds: number;
  failed_attempts: number;
}

export interface SystemStats {
  total_users: number;
  active_users: number;
  granted_attempts: number;
  denied_attempts: number;
  door_state: string;
  hardware_connected: boolean;
  hardware_is_mock: boolean;
  lockout_active: boolean;
  lockout_remaining_seconds: number;
  auth_mode?: AuthMode;
  liveness_required?: boolean;
  face_engine_available?: boolean;
  liveness_engine_available?: boolean;
}

export interface SystemSettings {
  com_port: string;
  baud_rate: number;
  timeout_seconds: number;
  auto_reconnect: boolean;
  auto_lock_duration_ms: number;
  servo_locked_angle: number;
  servo_unlocked_angle: number;
  similarity_threshold: number;
  confidence_threshold: number;
  vad_energy_threshold: number;
  min_speech_duration_ms: number;
  auth_mode: AuthMode;
  face_similarity_threshold: number;
  liveness_required: boolean;
  liveness_challenge_mode: 'PASSIVE_ONLY' | 'PASSIVE_AND_MOTION' | 'BLINK_OR_HEAD_TURN' | string;
  voice_anti_replay_enabled: boolean;
  voice_challenge_phrase: string;
  max_attempts: number;
  lockout_duration_seconds: number;
  auth_session_timeout_seconds: number;
  preferred_camera_id: string;
  preferred_mic_id: string;
  admin_pin_enabled: boolean;
  admin_pin?: string;
  new_admin_pin?: string;
}

export interface AccessLogItem {
  log_id: number;
  timestamp: string;
  user_id?: string;
  speaker_name: string;
  student_id?: string;
  command: string;
  similarity_score: number;
  decision: 'GRANTED' | 'DENIED' | 'LOCKED_OUT' | 'OPEN' | 'CLOSE' | 'UNLOCK' | 'LOCK' | string;
  arduino_ack?: string;
  event_category: string;
  result_detail?: string;
  photo_url?: string;
  auth_mode?: string;
  face_result?: string;
  voice_result?: string;
  liveness_status?: string;
  session_id?: string;
}

export interface WebSocketMessage {
  event: string;
  timestamp: string;
  data: any;
}
