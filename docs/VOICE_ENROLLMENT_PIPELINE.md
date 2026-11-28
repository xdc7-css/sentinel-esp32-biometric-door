# VOICE ENROLLMENT & BIOMETRIC PIPELINE SPECIFICATION
## Authorized Voice-Controlled Smart Door System

---

## 1. Overview & Pipeline Philosophy

The voice biometric enrollment process converts raw spoken utterances into a mathematical speaker profile (centroid embedding on a 192-dimensional unit hypersphere). Enrollment requires **five distinct, validated voice samples** of the access command `"OPEN"`.

The pipeline enforces a strict separation of concerns between:
1. **Automatic Speech Recognition (ASR)**: Verifies **WHAT** was spoken (must match `"OPEN"` with confidence $\ge 0.60$).
2. **Biometric Speaker Verification**: Verifies **WHO** spoke (extracts 192-dim x-vector embeddings and computes cosine similarity).

```mermaid
flowchart TD
    A["Browser Microphone Capture (MediaRecorder)"] --> B["Upload Audio Blob (WAV/WebM)"]
    B --> C["Audio Format Normalization (16kHz, Mono, Float32)"]
    C --> D{"Physical Checks (Duration 1.0s-5.0s, Size)"}
    D -- Fail --> ERR1["Return Validation Error"]
    D -- Pass --> E{"Signal Quality Checks (RMS > 0.005, SNR >= 10dB)"}
    E -- Fail --> ERR2["Return Audio Too Quiet / Noisy"]
    E -- Pass --> F{"Voice Activity Detection (Speech >= 300ms)"}
    F -- Fail --> ERR3["Return Insufficient Speech Detected"]
    F -- Pass --> G{"Vosk Offline ASR (Command == 'OPEN')"}
    G -- Fail --> ERR4["Return Command Not Recognized as OPEN"]
    G -- Pass --> H["Extract 192-dim Speaker Embedding (ECAPA-TDNN)"]
    H --> I{"Intra-Sample Consistency (Cosine Sim >= 0.50)"}
    I -- Fail --> ERR5["Return Inconsistent Speaker Sample"]
    I -- Pass --> J["Add to Session Sample Cache (Slot 1..5)"]
    J --> K{"All 5 Samples Collected?"}
    K -- No --> L["Advance Progress Counter (e.g., 3/5)"]
    K -- Yes --> M["Compute Centroid Embedding & Consistency Score"]
    M --> N["Persist User Profile, Photo & Biometric Embedding to SQLite"]
```

---

## 2. Multi-Stage Validation Criteria

Every submitted audio sample must pass eight sequential validation gates:

| Gate | Check | Parameter / Threshold | Failure Error Message |
|---|---|---|---|
| **Gate 1** | Container & Decode | Valid WAV, WebM, or OGG | `"Unsupported audio container format or corrupt stream."` |
| **Gate 2** | Utterance Duration | $1.0\text{s} \le \text{Duration} \le 5.0\text{s}$ | `"Audio duration ({duration:.1f}s) out of bounds [1.0s - 5.0s]."` |
| **Gate 3** | Signal Energy (RMS) | $\text{RMS} \ge 0.005$ | `"Recording is silent or microphone gain is too low."` |
| **Gate 4** | Clipping Detection | $< 5\%$ clipped samples ($\|x\| \ge 0.999$) | `"Audio signal is heavily clipped/distorted. Lower your microphone level."` |
| **Gate 5** | Signal-to-Noise Ratio | $\text{SNR} \ge 10.0\text{ dB}$ | `"Background noise too high (SNR: {snr:.1f} dB < 10 dB). Record in a quiet room."` |
| **Gate 6** | Voice Activity (VAD) | Spoken frames duration $\ge 300\text{ ms}$ | `"Insufficient voice activity detected. Speak the word 'OPEN' clearly."` |
| **Gate 7** | ASR Command Match | Vosk ASR detects `"OPEN"` ($\ge 0.60$) | `"Command not recognized as 'OPEN'. Please enunciate clearly."` |
| **Gate 8** | Speaker Consistency | Cosine similarity with previous samples $\ge 0.50$ | `"Voice profile differs significantly from previous samples. Ensure the same person is speaking."` |

---

## 3. Embedding Extraction & Aggregation

### 3.1 Feature Extraction
Audio is converted into a 192-dimensional vector $\mathbf{e} \in \mathbb{R}^{192}$:
- Primary Model: **SpeechBrain ECAPA-TDNN** (`speechbrain/spkrec-ecapa-voxceleb`).
- Acoustic Fallback: 192-band normalized spectral energy distribution (active in environments without PyTorch).
- Normalization:
  $$\hat{\mathbf{e}} = \frac{\mathbf{e}}{\|\mathbf{e}\|_2}$$

### 3.2 Pairwise Intra-Speaker Consistency
For $N$ collected sample embeddings $\{\hat{\mathbf{e}}_1, \hat{\mathbf{e}}_2, \dots, \hat{\mathbf{e}}_N\}$:
$$\text{Sim}(\hat{\mathbf{e}}_i, \hat{\mathbf{e}}_j) = \hat{\mathbf{e}}_i \cdot \hat{\mathbf{e}}_j$$
If $N \ge 2$, any new candidate $\hat{\mathbf{e}}_{new}$ must satisfy:
$$\frac{1}{N} \sum_{i=1}^N \text{Sim}(\hat{\mathbf{e}}_{new}, \hat{\mathbf{e}}_i) \ge 0.50$$

### 3.3 Centroid Aggregation
When all 5 samples are validated, the representative biometric profile $\mathbf{C}$ is calculated:
$$\mathbf{C}_{raw} = \frac{1}{5} \sum_{k=1}^5 \hat{\mathbf{e}}_k, \quad \hat{\mathbf{C}} = \frac{\mathbf{C}_{raw}}{\|\mathbf{C}_{raw}\|_2}$$
Mean intra-speaker consistency score:
$$\bar{S} = \frac{1}{10} \sum_{i=1}^{4} \sum_{j=i+1}^5 \text{Sim}(\hat{\mathbf{e}}_i, \hat{\mathbf{e}}_j)$$

---

## 4. Per-Sample Management & Interactive Workflow

The frontend enrollment workspace provides independent controls for each of the 5 sample slots:

```
[Sample 1]  ✓ VALIDATED (3.1s)   [Play] [Delete] [Re-record]
[Sample 2]  ✓ VALIDATED (2.9s)   [Play] [Delete] [Re-record]
[Sample 3]  ● RECORDING (00:02)  [Stop]
[Sample 4]  ○ PENDING
[Sample 5]  ○ PENDING
```

- **Audio Playback**: Each recorded sample can be listened to in the browser using the Web Audio API.
- **Independent Re-recording**: Deleting or re-recording sample 2 does not erase samples 1, 3, 4, or 5.
- **Complete Registration**: The button is enabled ONLY when:
  1. Full Name $\ne \emptyset$
  2. Student ID is unique and valid
  3. Profile photo is uploaded and verified
  4. All 5 sample slots are validated
  5. Centroid aggregation produces $\bar{S} \ge 0.60$
