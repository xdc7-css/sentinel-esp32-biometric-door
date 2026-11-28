import React, { useState, useEffect } from 'react';
import {
  Search,
  UserCheck,
  UserX,
  Trash2,
  Camera,
  Calendar,
  Clock,
  Shield,
  AlertCircle,
  Plus,
  RefreshCw,
  Mic,
  CheckCircle2,
  ScanFace,
  X,
  Loader2,
} from 'lucide-react';
import {
  listUsers,
  toggleUserStatus,
  deleteUser,
  updateUserPhoto,
  enrollUserFace,
  deleteUserFace,
  deleteUserVoice,
} from '../services/api';
import { useCamera } from '../hooks/useCamera';
import { User } from '../types';

interface UsersPageProps {
  onNavigateToEnroll: () => void;
  onReEnrollUser?: (user: User) => void;
}

export const UsersPage: React.FC<UsersPageProps> = ({
  onNavigateToEnroll,
  onReEnrollUser,
}) => {
  const [users, setUsers] = useState<User[]>([]);
  const [search, setSearch] = useState<string>('');
  const [loading, setLoading] = useState<boolean>(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [uploadingPhotoId, setUploadingPhotoId] = useState<string | null>(null);
  const [photoVersion, setPhotoVersion] = useState<number>(Date.now());

  // Live Camera Face Enrollment Modal state
  const [faceEnrollUser, setFaceEnrollUser] = useState<User | null>(null);
  const [faceBusy, setFaceBusy] = useState<boolean>(false);
  const [faceModalError, setFaceModalError] = useState<string | null>(null);

  const {
    videoRef,
    status: camStatus,
    error: camError,
    startCamera,
    stopCamera,
    captureFrameBurst,
  } = useCamera();

  const fetchUsers = async () => {
    try {
      setLoading(true);
      const data = await listUsers(search);
      setUsers(data);
    } catch (err: any) {
      setErrorMessage(`Failed to load identities: ${err.message}`);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchUsers();
  }, [search]);

  const openFaceEnrollModal = async (user: User) => {
    setFaceEnrollUser(user);
    setFaceModalError(null);
    await startCamera();
  };

  const closeFaceEnrollModal = () => {
    stopCamera();
    setFaceEnrollUser(null);
    setFaceBusy(false);
    setFaceModalError(null);
  };

  const handleCaptureAndEnrollFace = async () => {
    if (!faceEnrollUser || faceBusy) return;
    setFaceBusy(true);
    setFaceModalError(null);
    setErrorMessage(null);
    setSuccessMessage(null);

    try {
      const frames = await captureFrameBurst(5, 180);
      if (frames.length < 3) {
        throw new Error('Could not capture 3+ camera frames. Ensure webcam is active.');
      }
      const res = await enrollUserFace(faceEnrollUser.user_id, frames, false);
      setUsers((prev) => prev.map((u) => (u.user_id === res.user.user_id ? res.user : u)));
      setSuccessMessage(
        `${res.user.full_name}: Face biometrics enrolled (${res.sample_count} frames, consistency ${(res.consistency * 100).toFixed(1)}%).`
      );
      closeFaceEnrollModal();
    } catch (err: any) {
      setFaceModalError(err.message);
    } finally {
      setFaceBusy(false);
    }
  };

  const handleDeleteFace = async (user: User) => {
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const updated = await deleteUserFace(user.user_id);
      setUsers((prev) => prev.map((u) => (u.user_id === updated.user_id ? updated : u)));
      setSuccessMessage(`Facial biometrics removed for ${user.full_name}.`);
    } catch (err: any) {
      setErrorMessage(`Failed to remove facial biometrics: ${err.message}`);
    }
  };

  const handleDeleteVoice = async (user: User) => {
    setErrorMessage(null);
    setSuccessMessage(null);
    try {
      const updated = await deleteUserVoice(user.user_id);
      setUsers((prev) => prev.map((u) => (u.user_id === updated.user_id ? updated : u)));
      setSuccessMessage(`Voice biometrics removed for ${user.full_name}.`);
    } catch (err: any) {
      setErrorMessage(`Failed to remove voice biometrics: ${err.message}`);
    }
  };

  const handleToggleStatus = async (user: User) => {
    try {
      const nextStatus = user.status === 'ACTIVE' ? 'DISABLED' : 'ACTIVE';
      const updated = await toggleUserStatus(user.user_id, nextStatus);
      setUsers((prev) => prev.map((u) => (u.user_id === user.user_id ? updated : u)));
    } catch (err: any) {
      setErrorMessage(`Permission update failed: ${err.message}`);
    }
  };

  const handleDelete = async (userId: string) => {
    try {
      await deleteUser(userId);
      setUsers((prev) => prev.filter((u) => u.user_id !== userId));
      setConfirmDeleteId(null);
      setSuccessMessage('Identity removed.');
    } catch (err: any) {
      setErrorMessage(`Failed to delete user: ${err.message}`);
    }
  };

  const handlePhotoUpload = async (userId: string, e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      setErrorMessage(null);
      setSuccessMessage(null);
      setUploadingPhotoId(userId);
      try {
        const file = e.target.files[0];
        await updateUserPhoto(userId, file);
        setPhotoVersion(Date.now());
        setSuccessMessage('Display portrait updated (face biometrics remain independent).');
        await fetchUsers();
      } catch (err: any) {
        setErrorMessage(`Photo update failed: ${err.message}`);
      } finally {
        setUploadingPhotoId(null);
        e.target.value = '';
      }
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-white/[0.055]">
        <div>
          <h2 className="text-lg font-semibold text-[#F2F3F5]">Authorized Identities</h2>
          <p className="text-xs text-[#929BA7] mt-0.5">
            {users.length} enrolled profiles · {users.filter((u) => u.status === 'ACTIVE').length}{' '}
            active
          </p>
        </div>

        <button
          onClick={onNavigateToEnroll}
          className="inline-flex items-center space-x-2 px-4 py-2 rounded-lg text-xs font-semibold bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F] transition-colors cursor-pointer"
        >
          <Plus className="w-4 h-4" />
          <span>Enroll Identity</span>
        </button>
      </div>

      <div className="relative">
        <Search className="w-4 h-4 text-[#626D79] absolute left-3.5 top-3" />
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by full name or ID..."
          className="w-full bg-[#11151B] border border-white/[0.055] rounded-xl pl-10 pr-4 py-2.5 text-sm text-[#F2F3F5] placeholder:text-[#626D79] focus:outline-none focus:border-[#F59E0B]/60"
        />
      </div>

      {errorMessage && (
        <div className="bg-[#F04452]/10 border border-[#F04452]/30 text-[#F04452] px-4 py-3 rounded-xl flex items-center space-x-2 text-xs">
          <AlertCircle className="w-4 h-4 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}

      {successMessage && (
        <div className="bg-[#27C78B]/10 border border-[#27C78B]/30 text-[#27C78B] px-4 py-3 rounded-xl flex items-center space-x-2 text-xs">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{successMessage}</span>
        </div>
      )}

      {/* Face Enrollment Modal */}
      {faceEnrollUser && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-[#11151B] border border-white/[0.1] rounded-2xl p-6 space-y-4">
            <div className="flex items-center justify-between border-b border-white/[0.06] pb-3">
              <div>
                <h3 className="text-sm font-semibold text-[#F2F3F5]">
                  Enroll Facial Biometrics · {faceEnrollUser.full_name}
                </h3>
                <p className="text-[11px] text-[#929BA7]">
                  Look naturally at the webcam. Captures 5 live frames for encrypted 128-d face template.
                </p>
              </div>
              <button
                onClick={closeFaceEnrollModal}
                className="p-1.5 rounded-lg bg-[#171D25] text-[#929BA7] hover:text-white cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="relative aspect-[16/10] bg-[#090B0F] border border-white/[0.08] rounded-xl overflow-hidden">
              <video
                ref={videoRef}
                autoPlay
                playsInline
                muted
                className="w-full h-full object-cover"
              />
              {camStatus !== 'ready' && (
                <div className="absolute inset-0 flex flex-col items-center justify-center text-xs text-[#929BA7] p-4 text-center">
                  {camStatus === 'initializing' ? (
                    <>
                      <Loader2 className="w-6 h-6 text-[#F59E0B] animate-spin mb-2" />
                      <span>Initializing camera...</span>
                    </>
                  ) : (
                    <span>{camError || 'Camera inactive'}</span>
                  )}
                </div>
              )}
            </div>

            {faceModalError && (
              <div className="text-xs text-[#F04452] bg-[#F04452]/10 border border-[#F04452]/30 rounded-lg px-3 py-2">
                {faceModalError}
              </div>
            )}

            <div className="flex items-center justify-end space-x-2 pt-2">
              <button
                onClick={closeFaceEnrollModal}
                className="px-4 py-2 rounded-lg text-xs bg-[#171D25] text-[#929BA7] hover:text-white cursor-pointer"
              >
                Cancel
              </button>
              <button
                onClick={handleCaptureAndEnrollFace}
                disabled={camStatus !== 'ready' || faceBusy}
                className="inline-flex items-center space-x-2 px-4 py-2 rounded-lg text-xs font-semibold bg-[#F59E0B] hover:bg-[#FF8A26] text-[#090B0F] disabled:opacity-40 cursor-pointer"
              >
                <ScanFace className="w-4 h-4" />
                <span>{faceBusy ? 'Capturing & Encoding...' : 'Capture 5 Frames & Save'}</span>
              </button>
            </div>
          </div>
        </div>
      )}

      {loading ? (
        <div className="text-center py-12 text-[#929BA7] text-xs">Loading directory...</div>
      ) : users.length === 0 ? (
        <div className="bg-[#11151B] border border-white/[0.055] rounded-2xl p-12 text-center text-[#929BA7]">
          <Shield className="w-9 h-9 mx-auto mb-3 text-[#626D79]" />
          <div className="text-sm font-medium text-[#F2F3F5]">No Enrolled Identities</div>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {users.map((user) => {
            const isActive = user.status === 'ACTIVE';
            const hasVoice = Boolean(user.has_voice);
            const hasFace = Boolean(user.has_face);

            return (
              <div
                key={user.user_id}
                className={`bg-[#11151B] border rounded-xl p-5 flex flex-col justify-between transition-colors ${
                  isActive ? 'border-white/[0.055]' : 'border-[#F04452]/25 opacity-80'
                }`}
              >
                <div className="space-y-4">
                  <div className="flex items-start space-x-4">
                    <div className="relative w-18 h-22 rounded-lg overflow-hidden border border-white/[0.08] bg-[#090B0F] shrink-0">
                      {user.photo_url ? (
                        <img
                          src={`${user.photo_url}?v=${photoVersion}`}
                          alt={user.full_name}
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <div className="w-full h-full flex items-center justify-center text-[#626D79]">
                          <UserCheck className="w-5 h-5" />
                        </div>
                      )}

                      <label
                        title="Update display portrait"
                        className="absolute inset-0 bg-black/60 opacity-0 hover:opacity-100 flex items-center justify-center text-white cursor-pointer transition-opacity"
                      >
                        <Camera className="w-4 h-4" />
                        <input
                          type="file"
                          accept="image/png,image/jpeg,image/webp"
                          onChange={(e) => handlePhotoUpload(user.user_id, e)}
                          className="hidden"
                        />
                      </label>
                    </div>

                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <span
                          className={`text-[10px] font-mono px-2 py-0.5 rounded border ${
                            isActive
                              ? 'bg-[#27C78B]/10 text-[#27C78B] border-[#27C78B]/30'
                              : 'bg-[#F04452]/10 text-[#F04452] border-[#F04452]/30'
                          }`}
                        >
                          {isActive ? 'ACTIVE' : 'DISABLED'}
                        </span>
                        <span className="text-[11px] font-mono text-[#626D79]">
                          ID {user.student_id}
                        </span>
                      </div>
                      <div className="text-base font-semibold text-[#F2F3F5] truncate">
                        {user.full_name}
                      </div>

                      {/* Biometric Modalities Badges */}
                      <div className="flex flex-wrap items-center gap-1.5 mt-2">
                        <span
                          className={`inline-flex items-center space-x-1 px-2 py-0.5 rounded text-[10px] font-mono border ${
                            hasVoice
                              ? 'bg-[#F59E0B]/10 border-[#F59E0B]/30 text-[#FFB84D]'
                              : 'bg-[#090B0F] border-white/[0.06] text-[#626D79]'
                          }`}
                        >
                          <Mic className="w-2.5 h-2.5" />
                          <span>{hasVoice ? `Voice (${user.sample_count})` : 'No Voice'}</span>
                        </span>

                        <span
                          className={`inline-flex items-center space-x-1 px-2 py-0.5 rounded text-[10px] font-mono border ${
                            hasFace
                              ? 'bg-[#27C78B]/10 border-[#27C78B]/30 text-[#27C78B]'
                              : 'bg-[#090B0F] border-white/[0.06] text-[#626D79]'
                          }`}
                        >
                          <ScanFace className="w-2.5 h-2.5" />
                          <span>
                            {hasFace ? `Face (${user.face_sample_count || 1})` : 'No Face'}
                          </span>
                        </span>
                      </div>
                    </div>
                  </div>

                  <div className="pt-3 border-t border-white/[0.055] space-y-1.5 text-xs text-[#929BA7]">
                    <div className="flex items-center justify-between">
                      <span className="flex items-center space-x-1.5">
                        <Calendar className="w-3.5 h-3.5 text-[#626D79]" />
                        <span>Enrolled</span>
                      </span>
                      <span className="font-mono text-[#F2F3F5]">
                        {user.enrolled_at ? new Date(user.enrolled_at).toLocaleDateString() : 'N/A'}
                      </span>
                    </div>

                    <div className="flex items-center justify-between">
                      <span className="flex items-center space-x-1.5">
                        <Clock className="w-3.5 h-3.5 text-[#626D79]" />
                        <span>Last Auth</span>
                      </span>
                      <span className="font-mono text-[#F2F3F5]">
                        {user.last_accessed_at
                          ? new Date(user.last_accessed_at).toLocaleString([], {
                              month: 'short',
                              day: '2-digit',
                              hour: '2-digit',
                              minute: '2-digit',
                            })
                          : 'Never'}
                      </span>
                    </div>
                  </div>
                </div>

                <div className="space-y-2 pt-4 mt-4 border-t border-white/[0.055]">
                  {/* Independent Biometric Enrollment & Removal Row */}
                  <div className="flex flex-wrap items-center gap-1.5">
                    <button
                      onClick={() => openFaceEnrollModal(user)}
                      className="px-2.5 py-1.5 rounded-lg text-[11px] font-medium bg-[#171D25] hover:bg-[#1C232D] text-[#27C78B] border border-white/[0.06] cursor-pointer inline-flex items-center space-x-1.5"
                    >
                      <ScanFace className="w-3.5 h-3.5" />
                      <span>{hasFace ? 'Re-enroll Face' : 'Enroll Face'}</span>
                    </button>

                    {onReEnrollUser && (
                      <button
                        onClick={() => onReEnrollUser(user)}
                        className="px-2.5 py-1.5 rounded-lg text-[11px] font-medium bg-[#171D25] hover:bg-[#1C232D] text-[#FFB84D] border border-white/[0.06] cursor-pointer inline-flex items-center space-x-1.5"
                      >
                        <RefreshCw className="w-3.5 h-3.5" />
                        <span>{hasVoice ? 'Re-enroll Voice' : 'Enroll Voice'}</span>
                      </button>
                    )}

                    {hasFace && (
                      <button
                        onClick={() => handleDeleteFace(user)}
                        className="px-2 py-1.5 rounded-lg text-[10px] font-mono bg-[#090B0F] hover:bg-[#F04452]/15 text-[#929BA7] hover:text-[#F04452] border border-white/[0.06] cursor-pointer"
                        title="Delete face template only"
                      >
                        -Face
                      </button>
                    )}

                    {hasVoice && (
                      <button
                        onClick={() => handleDeleteVoice(user)}
                        className="px-2 py-1.5 rounded-lg text-[10px] font-mono bg-[#090B0F] hover:bg-[#F04452]/15 text-[#929BA7] hover:text-[#F04452] border border-white/[0.06] cursor-pointer"
                        title="Delete voice template only"
                      >
                        -Voice
                      </button>
                    )}
                  </div>

                  {/* Account Actions Row */}
                  <div className="flex items-center gap-2">
                    <label className="px-2.5 py-1.5 rounded-lg text-xs font-medium bg-[#171D25] hover:bg-[#1C232D] text-[#F2F3F5] border border-white/[0.06] cursor-pointer inline-flex items-center space-x-1.5">
                      <Camera
                        className={`w-3.5 h-3.5 text-[#F59E0B] ${
                          uploadingPhotoId === user.user_id ? 'animate-pulse' : ''
                        }`}
                      />
                      <span>{uploadingPhotoId === user.user_id ? 'Saving...' : 'Photo'}</span>
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        onChange={(e) => handlePhotoUpload(user.user_id, e)}
                        className="hidden"
                      />
                    </label>

                    <button
                      onClick={() => handleToggleStatus(user)}
                      className={`flex-1 py-1.5 px-2.5 rounded-lg text-xs font-medium cursor-pointer inline-flex items-center justify-center space-x-1.5 border ${
                        isActive
                          ? 'bg-[#171D25] hover:bg-[#1C232D] text-[#929BA7] hover:text-[#F2F3F5] border-white/[0.06]'
                          : 'bg-[#27C78B] text-[#090B0F] font-semibold border-[#27C78B]'
                      }`}
                    >
                      {isActive ? (
                        <>
                          <UserX className="w-3.5 h-3.5" />
                          <span>Disable</span>
                        </>
                      ) : (
                        <>
                          <UserCheck className="w-3.5 h-3.5" />
                          <span>Enable</span>
                        </>
                      )}
                    </button>

                    {confirmDeleteId === user.user_id ? (
                      <div className="flex items-center space-x-1">
                        <button
                          onClick={() => handleDelete(user.user_id)}
                          className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-[#F04452] text-white cursor-pointer"
                        >
                          Confirm
                        </button>
                        <button
                          onClick={() => setConfirmDeleteId(null)}
                          className="px-2 py-1.5 rounded-lg text-xs bg-[#1C232D] text-[#929BA7] cursor-pointer"
                        >
                          Cancel
                        </button>
                      </div>
                    ) : (
                      <button
                        onClick={() => setConfirmDeleteId(user.user_id)}
                        className="p-1.5 rounded-lg bg-[#171D25] hover:bg-[#F04452]/15 text-[#F04452] border border-white/[0.06] cursor-pointer"
                        title="Delete user"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
