/**
 * MediNear AI 5.0 — My Health Hub Interactive Client Controller (health_hub.js)
 * Manages all 6 modules: AI Companion, Medical Reports, Family Health,
 * Medicine Tracker, Video Consultations, and Health History.
 */

document.addEventListener('DOMContentLoaded', () => {
  initHealthHub();
});

function initHealthHub() {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || '';

  // ---------------------------------------------------------------------------
  // 1. Tab Navigation & URL Synchronization
  // ---------------------------------------------------------------------------
  const urlParams = new URLSearchParams(window.location.search);
  const requestedTab = urlParams.get('tab') || 'companion';
  const triggerTabBtn = document.querySelector(`#hubTabs button[data-tab="${requestedTab}"]`);
  if (triggerTabBtn) {
    const tab = new bootstrap.Tab(triggerTabBtn);
    tab.show();
  }

  document.querySelectorAll('#hubTabs button[data-bs-toggle="pill"]').forEach(btn => {
    btn.addEventListener('shown.bs.tab', (e) => {
      const tabName = e.target.getAttribute('data-tab');
      if (tabName) {
        const newUrl = new URL(window.location);
        newUrl.searchParams.set('tab', tabName);
        window.history.replaceState({}, '', newUrl);

        if (tabName === 'reports') {
          loadReportTrends();
        } else if (tabName === 'history') {
          loadHealthHistory();
        }
      }
    });
  });

  // ---------------------------------------------------------------------------
  // 2. Module 1: AI Personal Health Companion
  // ---------------------------------------------------------------------------
  const companionForm = document.getElementById('companionChatForm');
  const companionInput = document.getElementById('companionUserInput');
  const companionMessages = document.getElementById('companionMessages');
  const companionLangGroup = document.getElementById('companionLangGroup');
  let companionLang = 'en';

  if (companionLangGroup) {
    companionLangGroup.querySelectorAll('.btn-lang').forEach(btn => {
      btn.addEventListener('click', () => {
        companionLangGroup.querySelectorAll('.btn-lang').forEach(b => b.classList.remove('active', 'btn-primary'));
        companionLangGroup.querySelectorAll('.btn-lang').forEach(b => b.classList.add('btn-outline-secondary'));
        btn.classList.add('active', 'btn-primary');
        btn.classList.remove('btn-outline-secondary');
        companionLang = btn.getAttribute('data-lang') || 'en';
      });
    });
  }

  // Suggested Prompts
  document.querySelectorAll('.prompt-chip-hub').forEach(chip => {
    chip.addEventListener('click', () => {
      const text = chip.getAttribute('data-prompt');
      if (text && companionInput) {
        companionInput.value = text;
        companionForm.dispatchEvent(new Event('submit'));
      }
    });
  });

  if (companionForm && companionInput && companionMessages) {
    companionForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const message = companionInput.value.trim();
      if (!message) return;

      // Append user bubble
      appendChatBubble('user', message);
      companionInput.value = '';
      companionMessages.scrollTop = companionMessages.scrollHeight;

      // Show typing indicator
      const typingEl = document.createElement('div');
      typingEl.className = 'chat-bubble ai typing-indicator-bubble text-muted';
      typingEl.innerHTML = '<i class="bi bi-robot me-1"></i> MediNear AI analyzing health context...';
      companionMessages.appendChild(typingEl);
      companionMessages.scrollTop = companionMessages.scrollHeight;

      try {
        const res = await fetch('/api/health-companion/chat', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify({
            message: message,
            language: companionLang,
            family_member_id: document.getElementById('companionFamilySelect')?.value || null
          })
        });

        typingEl.remove();
        const data = await res.json();

        if (data.reply_text) {
          appendAiResponse(data);
        } else {
          appendChatBubble('ai', data.message || 'I could not process that request. Please try again.');
        }
      } catch (err) {
        typingEl.remove();
        appendChatBubble('ai', 'Error connecting to healthcare service. Please check your network.');
      }
    });
  }

  function appendChatBubble(sender, text) {
    const bubble = document.createElement('div');
    bubble.className = `chat-bubble ${sender}`;
    bubble.textContent = text;
    companionMessages.appendChild(bubble);
    companionMessages.scrollTop = companionMessages.scrollHeight;
  }

  function appendAiResponse(data) {
    const wrapper = document.createElement('div');
    wrapper.className = 'chat-bubble ai';

    // Emergency alert pill if triggered
    let emergencyAlertHtml = '';
    if (data.is_emergency) {
      emergencyAlertHtml = `
        <div class="alert alert-danger py-2 px-3 mb-2 rounded-3 border-danger fw-bold" style="font-size: 0.85rem;">
          <i class="bi bi-exclamation-octagon-fill text-danger me-1"></i> Acute Emergency Triage Triggered
        </div>
      `;
    }

    // Format text paragraphs
    const formattedText = data.reply_text.split('\n\n').map(p => `<p class="mb-2">${escapeHtml(p)}</p>`).join('');

    // Context used pills
    let contextHtml = '';
    if (data.patient_context && (data.patient_context.allergies?.length || data.patient_context.chronic_conditions?.length)) {
      contextHtml = `
        <div class="d-flex flex-wrap gap-1 mt-2 mb-2">
          ${(data.patient_context.allergies || []).map(a => `<span class="context-pill-badge"><i class="bi bi-shield-exclamation text-danger"></i> Allergy: ${escapeHtml(a)}</span>`).join('')}
          ${(data.patient_context.chronic_conditions || []).map(c => `<span class="context-pill-badge"><i class="bi bi-heart-pulse text-info"></i> Condition: ${escapeHtml(c)}</span>`).join('')}
        </div>
      `;
    }

    // Recommended doctors cards
    let doctorsHtml = '';
    if (data.doctors && data.doctors.length > 0) {
      doctorsHtml = `
        <div class="mt-3 pt-2 border-top">
          <div class="fw-bold text-dark mb-2" style="font-size: 0.82rem;">
            <i class="bi bi-person-badge-fill text-primary me-1"></i> Recommended Verified Practitioners in Siliguri:
          </div>
          <div class="row g-2">
            ${data.doctors.slice(0, 2).map(doc => `
              <div class="col-sm-6">
                <div class="p-2 border rounded-3 bg-light d-flex align-items-center justify-content-between gap-2">
                  <div>
                    <div class="fw-semibold text-dark" style="font-size: 0.84rem;">${escapeHtml(doc.name)}</div>
                    <div class="text-muted" style="font-size: 0.74rem;">${escapeHtml(doc.specialty)} &bull; ${escapeHtml(doc.locality || 'Siliguri')}</div>
                  </div>
                  <a href="/health-hub?tab=consultations&doctor_id=${doc.id}" class="btn btn-sm btn-outline-primary py-0 px-2" style="font-size: 0.75rem;">
                    Consult
                  </a>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      `;
    }

    // Medical disclaimer
    const disclaimerHtml = `
      <div class="mt-2 text-muted" style="font-size: 0.72rem; line-height: 1.3;">
        <i class="bi bi-info-circle me-1"></i> ${escapeHtml(data.disclaimer || '')}
      </div>
    `;

    wrapper.innerHTML = emergencyAlertHtml + formattedText + contextHtml + doctorsHtml + disclaimerHtml;
    companionMessages.appendChild(wrapper);
    companionMessages.scrollTop = companionMessages.scrollHeight;
  }

  // Profile Update Form
  const profileForm = document.getElementById('editHealthProfileForm');
  if (profileForm) {
    profileForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(profileForm);
      const payload = {
        date_of_birth: formData.get('date_of_birth'),
        gender: formData.get('gender'),
        blood_group: formData.get('blood_group'),
        height_cm: formData.get('height_cm') ? parseFloat(formData.get('height_cm')) : null,
        weight_kg: formData.get('weight_kg') ? parseFloat(formData.get('weight_kg')) : null,
        allergies: (formData.get('allergies') || '').split(',').map(s => s.trim()).filter(Boolean),
        chronic_conditions: (formData.get('chronic_conditions') || '').split(',').map(s => s.trim()).filter(Boolean),
        current_medications: formData.get('current_medications'),
        past_surgeries: formData.get('past_surgeries'),
        emergency_contact_name: formData.get('emergency_contact_name'),
        emergency_contact_phone: formData.get('emergency_contact_phone'),
        emergency_contact_relation: formData.get('emergency_contact_relation')
      };

      try {
        const res = await fetch('/api/health-companion/profile/update', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Health profile updated successfully.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('editProfileModal'));
          if (modal) modal.hide();
          setTimeout(() => window.location.reload(), 800);
        } else {
          showToast(data.message || 'Update failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error updating profile.', 'danger');
      }
    });
  }

  // ---------------------------------------------------------------------------
  // 3. Module 2: Medical Reports Analyzer & Uploader
  // ---------------------------------------------------------------------------
  const uploadReportForm = document.getElementById('uploadReportForm');
  if (uploadReportForm) {
    uploadReportForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const fileInput = document.getElementById('reportFileInput');
      if (!fileInput || !fileInput.files.length) {
        showToast('Please select a PDF or image medical report file.', 'warning');
        return;
      }

      const file = fileInput.files[0];
      if (file.size > 10 * 1024 * 1024) {
        showToast('File size exceeds the 10MB limit.', 'warning');
        return;
      }

      const submitBtn = document.getElementById('btnSubmitReportUpload');
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Analyzing via PyMuPDF/OCR...';
      }

      const formData = new FormData(uploadReportForm);
      try {
        const res = await fetch('/api/reports/upload', {
          method: 'POST',
          headers: {
            'X-CSRFToken': csrfToken
          },
          body: formData
        });
        const data = await res.json();
        if (data.success) {
          showToast('Medical report analyzed and saved successfully.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('uploadReportModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            const newUrl = new URL(window.location);
            newUrl.searchParams.set('tab', 'reports');
            window.location.href = newUrl.toString();
          }, 800);
        } else {
          showToast(data.message || 'Upload analysis failed.', 'danger');
          if (submitBtn) {
            submitBtn.disabled = false;
            submitBtn.innerHTML = '<i class="bi bi-cloud-arrow-up-fill me-1"></i> Upload &amp; Analyze';
          }
        }
      } catch (err) {
        showToast('Server connection error while analyzing report.', 'danger');
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.innerHTML = '<i class="bi bi-cloud-arrow-up-fill me-1"></i> Upload &amp; Analyze';
        }
      }
    });
  }

  // View Report Details Modal trigger
  document.querySelectorAll('.btn-view-report-detail').forEach(btn => {
    btn.addEventListener('click', async () => {
      const reportId = btn.getAttribute('data-report-id');
      if (!reportId) return;

      const modalTitle = document.getElementById('reportDetailModalTitle');
      const modalBody = document.getElementById('reportDetailModalBody');
      if (modalTitle) modalTitle.textContent = 'Loading Report...';
      if (modalBody) modalBody.innerHTML = '<div class="text-center py-5"><div class="spinner-border text-primary"></div><p class="mt-2 text-muted">Retrieving diagnostic parameters...</p></div>';

      const modal = new bootstrap.Modal(document.getElementById('reportDetailModal'));
      modal.show();

      try {
        const res = await fetch(`/api/reports/${reportId}`);
        const data = await res.json();
        if (data.success && data.report) {
          renderReportDetailModal(data.report);
        } else {
          if (modalBody) modalBody.innerHTML = `<div class="alert alert-danger">${data.message || 'Report not found.'}</div>`;
        }
      } catch (err) {
        if (modalBody) modalBody.innerHTML = '<div class="alert alert-danger">Error retrieving report details.</div>';
      }
    });
  });

  function renderReportDetailModal(rep) {
    const modalTitle = document.getElementById('reportDetailModalTitle');
    const modalBody = document.getElementById('reportDetailModalBody');
    if (modalTitle) modalTitle.textContent = rep.report_title;

    let resultsRows = '';
    if (rep.results && rep.results.length > 0) {
      resultsRows = rep.results.map(r => {
        let pillClass = 'status-pill normal';
        if (r.status === 'HIGH') pillClass = 'status-pill high';
        else if (r.status === 'LOW') pillClass = 'status-pill low';
        else if (r.status === 'CRITICAL') pillClass = 'status-pill critical';

        return `
          <tr>
            <td>
              <div class="fw-semibold text-dark">${escapeHtml(r.test_name)}</div>
              <div class="text-muted" style="font-size: 0.74rem;">${escapeHtml(r.terminology_explanation || '')}</div>
            </td>
            <td><strong>${escapeHtml(r.value_text)}</strong> ${escapeHtml(r.unit || '')}</td>
            <td><span class="${pillClass}">${escapeHtml(r.status)}</span></td>
            <td class="text-muted" style="font-size: 0.82rem;">${escapeHtml(r.reference_text || '-')}</td>
            <td class="text-muted" style="font-size: 0.78rem;">${escapeHtml(r.clinical_note || '')}</td>
          </tr>
        `;
      }).join('');
    } else {
      resultsRows = '<tr><td colspan="5" class="text-center py-3 text-muted">No standardized laboratory values extracted. Original report preserved.</td></tr>';
    }

    if (modalBody) {
      modalBody.innerHTML = `
        <div class="p-3 bg-light rounded-3 mb-3 border">
          <div class="row g-2" style="font-size: 0.85rem;">
            <div class="col-sm-6"><strong>Patient:</strong> ${escapeHtml(rep.patient_name)}</div>
            <div class="col-sm-6"><strong>Report Date:</strong> ${escapeHtml(rep.report_date || 'N/A')}</div>
            <div class="col-sm-6"><strong>Laboratory:</strong> ${escapeHtml(rep.laboratory_name)}</div>
            <div class="col-sm-6"><strong>OCR Engine:</strong> <span class="badge bg-secondary">${escapeHtml(rep.ocr_engine)}</span></div>
          </div>
        </div>

        <div class="alert alert-info py-2 px-3 mb-3 border-info" style="font-size: 0.85rem;">
          <div class="fw-bold mb-1"><i class="bi bi-stars text-primary me-1"></i> AI Diagnostic Summary:</div>
          <p class="mb-0 text-dark">${escapeHtml(rep.ai_summary || 'Summary unavailable.')}</p>
        </div>

        <div class="table-responsive mb-3 border rounded-3">
          <table class="table table-hover align-middle mb-0" style="font-size: 0.84rem;">
            <thead class="table-light">
              <tr>
                <th>Test Parameter</th>
                <th>Result</th>
                <th>Status</th>
                <th>Reference Range</th>
                <th>Clinical Note</th>
              </tr>
            </thead>
            <tbody>
              ${resultsRows}
            </tbody>
          </table>
        </div>

        <div class="d-flex justify-content-between align-items-center flex-wrap gap-2 pt-2 border-top">
          <a href="/reports/file/${rep.id}" target="_blank" class="btn btn-sm btn-outline-dark">
            <i class="bi bi-file-earmark-arrow-down me-1"></i> View Original File
          </a>
          <button type="button" class="btn btn-sm btn-primary" onclick="window.print()">
            <i class="bi bi-printer me-1"></i> Print Summary
          </button>
        </div>
      `;
    }
  }

  // Report Trends Chart (Chart.js)
  let trendChartInstance = null;
  const trendSelect = document.getElementById('trendBiomarkerSelect');
  if (trendSelect) {
    trendSelect.addEventListener('change', () => {
      loadReportTrends(trendSelect.value);
    });
  }

  async function loadReportTrends(markerName = 'Hemoglobin') {
    const canvas = document.getElementById('reportTrendCanvas');
    if (!canvas || typeof Chart === 'undefined') return;

    try {
      const res = await fetch(`/api/reports/compare?test_name=${encodeURIComponent(markerName)}`);
      const data = await res.json();
      if (!data.trends || data.trends.length === 0) return;

      const labels = data.trends.map(t => t.date);
      const values = data.trends.map(t => t.measured_value);
      const unit = data.trends[0]?.unit || '';

      if (trendChartInstance) {
        trendChartInstance.destroy();
      }

      trendChartInstance = new Chart(canvas, {
        type: 'line',
        data: {
          labels: labels,
          datasets: [{
            label: `${markerName} (${unit})`,
            data: values,
            borderColor: '#0284c7',
            backgroundColor: 'rgba(2, 132, 199, 0.1)',
            fill: true,
            tension: 0.3,
            pointBackgroundColor: '#0284c7',
            pointRadius: 5
          }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: {
            legend: { display: true, position: 'top' },
            tooltip: {
              callbacks: {
                label: (ctx) => `${ctx.dataset.label}: ${ctx.raw} ${unit}`
              }
            }
          },
          scales: {
            y: {
              beginAtZero: false,
              title: { display: true, text: unit }
            }
          }
        }
      });
    } catch (e) {
      console.warn('Could not load biomarker trends chart:', e);
    }
  }

  // ---------------------------------------------------------------------------
  // 4. Module 3: Family Health Management
  // ---------------------------------------------------------------------------
  const addFamilyForm = document.getElementById('addFamilyMemberForm');
  if (addFamilyForm) {
    addFamilyForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(addFamilyForm);
      const payload = {
        name: formData.get('name'),
        relationship: formData.get('relationship'),
        gender: formData.get('gender'),
        date_of_birth: formData.get('date_of_birth'),
        blood_group: formData.get('blood_group'),
        emergency_phone: formData.get('emergency_phone'),
        allergies: (formData.get('allergies') || '').split(',').map(s => s.trim()).filter(Boolean),
        chronic_conditions: (formData.get('chronic_conditions') || '').split(',').map(s => s.trim()).filter(Boolean),
        notes: formData.get('notes')
      };

      try {
        const res = await fetch('/api/family/members/add', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Family member profile created.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('addFamilyMemberModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            const newUrl = new URL(window.location);
            newUrl.searchParams.set('tab', 'family');
            window.location.href = newUrl.toString();
          }, 800);
        } else {
          showToast(data.message || 'Creation failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error adding family member.', 'danger');
      }
    });
  }

  // Delete family member
  document.querySelectorAll('.btn-delete-family-member').forEach(btn => {
    btn.addEventListener('click', async () => {
      const memberId = btn.getAttribute('data-member-id');
      const memberName = btn.getAttribute('data-member-name') || 'this member';
      if (!memberId) return;

      if (!confirm(`Are you sure you want to remove ${memberName} from your family healthcare group? All associated records will be detached.`)) {
        return;
      }

      try {
        const res = await fetch(`/api/family/members/${memberId}/delete`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          }
        });
        const data = await res.json();
        if (data.success) {
          showToast('Family profile removed.', 'info');
          setTimeout(() => window.location.reload(), 600);
        } else {
          showToast(data.message || 'Delete operation failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error deleting family profile.', 'danger');
      }
    });
  });

  // Toggle family permissions
  document.querySelectorAll('.family-perm-switch').forEach(toggle => {
    toggle.addEventListener('change', async () => {
      const memberId = toggle.getAttribute('data-member-id');
      const permKey = toggle.getAttribute('data-perm');
      const isChecked = toggle.checked;

      const payload = {};
      payload[permKey] = isChecked;

      try {
        const res = await fetch(`/api/family/members/${memberId}/permissions`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Access permissions updated.', 'success');
        } else {
          showToast(data.message || 'Permission update failed.', 'warning');
          toggle.checked = !isChecked;
        }
      } catch (err) {
        showToast('Network error updating permissions.', 'danger');
        toggle.checked = !isChecked;
      }
    });
  });

  // ---------------------------------------------------------------------------
  // 5. Module 4: Smart Medicine Reminder
  // ---------------------------------------------------------------------------
  // Action buttons: Taken / Skipped
  document.querySelectorAll('.btn-dose-action').forEach(btn => {
    btn.addEventListener('click', async () => {
      const doseId = btn.getAttribute('data-dose-id');
      const action = btn.getAttribute('data-action');
      if (!doseId || !action) return;

      btn.disabled = true;
      try {
        const res = await fetch(`/api/reminders/doses/${doseId}/status`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify({ action: action })
        });
        const data = await res.json();
        if (data.success) {
          showToast(data.message || `Dose marked as ${action}.`, 'success');
          // Update UI card directly
          const card = document.getElementById(`doseCard-${doseId}`);
          if (card) {
            if (action === 'TAKEN') {
              card.className = 'dose-slot-card taken';
              card.querySelector('.dose-status-badge').innerHTML = '<span class="badge bg-success"><i class="bi bi-check2-circle"></i> Taken</span>';
            } else if (action === 'SKIPPED') {
              card.className = 'dose-slot-card missed';
              card.querySelector('.dose-status-badge').innerHTML = '<span class="badge bg-secondary">Skipped</span>';
            }
          }
          if (data.is_refill_needed) {
            showToast(`Refill alert: ${data.remaining_quantity} doses remaining.`, 'warning');
          }
        } else {
          showToast(data.message || 'Could not update dose.', 'danger');
          btn.disabled = false;
        }
      } catch (err) {
        showToast('Network error updating medication dose.', 'danger');
        btn.disabled = false;
      }
    });
  });

  // Add new medicine schedule form
  const addScheduleForm = document.getElementById('addMedicineScheduleForm');
  if (addScheduleForm) {
    addScheduleForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(addScheduleForm);
      const payload = {
        medicine_name: formData.get('medicine_name'),
        dosage: formData.get('dosage'),
        instructions: formData.get('instructions'),
        start_date: formData.get('start_date'),
        end_date: formData.get('end_date') || null,
        schedule_morning: formData.get('schedule_morning') === 'on',
        morning_time: formData.get('morning_time') || '08:00',
        schedule_afternoon: formData.get('schedule_afternoon') === 'on',
        afternoon_time: formData.get('afternoon_time') || '13:00',
        schedule_night: formData.get('schedule_night') === 'on',
        night_time: formData.get('night_time') || '20:30',
        total_quantity: parseInt(formData.get('total_quantity') || '30'),
        refill_threshold: parseInt(formData.get('refill_threshold') || '5'),
        family_member_id: formData.get('family_member_id') ? parseInt(formData.get('family_member_id')) : null
      };

      try {
        const res = await fetch('/api/reminders/schedules/add', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Medication schedule configured.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('addScheduleModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            const newUrl = new URL(window.location);
            newUrl.searchParams.set('tab', 'reminders');
            window.location.href = newUrl.toString();
          }, 800);
        } else {
          showToast(data.message || 'Schedule configuration failed.', 'danger');
        }
      } catch (err) {
        showToast('Network error saving medication schedule.', 'danger');
      }
    });
  }

  // ---------------------------------------------------------------------------
  // 6. Module 5: Video Consultation Booking
  // ---------------------------------------------------------------------------
  const bookVideoForm = document.getElementById('bookVideoConsultationForm');
  if (bookVideoForm) {
    bookVideoForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const formData = new FormData(bookVideoForm);
      const payload = {
        doctor_id: parseInt(formData.get('doctor_id')),
        appointment_date: formData.get('appointment_date'),
        time_slot: formData.get('time_slot'),
        symptoms: formData.get('symptoms'),
        family_member_id: formData.get('family_member_id') ? parseInt(formData.get('family_member_id')) : null
      };

      const btn = document.getElementById('btnSubmitBookVideo');
      if (btn) btn.disabled = true;

      try {
        const res = await fetch('/api/video/consultations/book', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': csrfToken
          },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (data.success) {
          showToast('Video consultation scheduled. Room generated.', 'success');
          const modal = bootstrap.Modal.getInstance(document.getElementById('bookVideoModal'));
          if (modal) modal.hide();
          setTimeout(() => {
            window.location.href = `/video/room/${data.session.room_id}`;
          }, 900);
        } else {
          showToast(data.message || 'Consultation booking failed.', 'danger');
          if (btn) btn.disabled = false;
        }
      } catch (err) {
        showToast('Network error booking video consultation.', 'danger');
        if (btn) btn.disabled = false;
      }
    });
  }

  // ---------------------------------------------------------------------------
  // 7. Module 6: Health History Timeline
  // ---------------------------------------------------------------------------
  async function loadHealthHistory() {
    const timelineEl = document.getElementById('healthHistoryTimeline');
    if (!timelineEl) return;

    try {
      const res = await fetch('/api/health-history');
      const data = await res.json();
      if (!data.events || data.events.length === 0) {
        timelineEl.innerHTML = '<div class="text-center py-4 text-muted"><i class="bi bi-calendar-x fs-3 d-block mb-2"></i>No recorded health milestones yet.</div>';
        return;
      }

      timelineEl.innerHTML = data.events.map(ev => {
        let badgeColor = 'bg-primary';
        let icon = 'bi-circle-fill';
        if (ev.type === 'report') { badgeColor = 'bg-info'; icon = 'bi-file-earmark-medical'; }
        else if (ev.type === 'consultation') { badgeColor = 'bg-danger'; icon = 'bi-camera-video'; }
        else if (ev.type === 'prescription') { badgeColor = 'bg-success'; icon = 'bi-prescription2'; }
        else if (ev.type === 'dose') { badgeColor = 'bg-warning text-dark'; icon = 'bi-capsule'; }

        return `
          <div class="timeline-item">
            <div class="timeline-dot"><i class="bi ${icon} text-primary" style="font-size: 0.6rem;"></i></div>
            <div class="card p-3 border shadow-sm rounded-3">
              <div class="d-flex justify-content-between align-items-center mb-1">
                <span class="badge ${badgeColor}">${escapeHtml(ev.category || ev.type)}</span>
                <span class="text-muted" style="font-size: 0.78rem;">${escapeHtml(ev.date || '')}</span>
              </div>
              <h6 class="fw-bold mb-1">${escapeHtml(ev.title)}</h6>
              <p class="text-secondary mb-0" style="font-size: 0.85rem;">${escapeHtml(ev.description || '')}</p>
            </div>
          </div>
        `;
      }).join('');
    } catch (e) {
      console.warn('Could not load health history:', e);
    }
  }

  // Helper utility functions
  function showToast(msg, type = 'info') {
    let container = document.getElementById('hubToastContainer');
    if (!container) {
      container = document.createElement('div');
      container.id = 'hubToastContainer';
      container.className = 'toast-container position-fixed bottom-0 end-0 p-3';
      container.style.zIndex = '1090';
      document.body.appendChild(container);
    }

    const toastEl = document.createElement('div');
    toastEl.className = `toast align-items-center text-bg-${type} border-0 show shadow-lg mb-2`;
    toastEl.setAttribute('role', 'alert');
    toastEl.innerHTML = `
      <div class="d-flex">
        <div class="toast-body">${escapeHtml(msg)}</div>
        <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>
    `;
    container.appendChild(toastEl);
    setTimeout(() => {
      toastEl.classList.remove('show');
      toastEl.remove();
    }, 4500);
  }

  function escapeHtml(str) {
    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }
}

