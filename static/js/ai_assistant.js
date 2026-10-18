/**
 * MediNear AI — Smart Healthcare & Doctor Finder
 * AI Assistant Chat Script with Siliguri Location Awareness (ai_assistant.js)
 */

document.addEventListener('DOMContentLoaded', () => {
  initAiAssistant();
});

function initAiAssistant() {
  const form = document.getElementById('aiChatInputForm');
  const input = document.getElementById('aiUserInput');
  const chatFlow = document.getElementById('chatMessagesFlow');
  const typingIndicator = document.getElementById('aiTypingIndicator');
  const clearBtn = document.getElementById('btnClearChat');
  const langToggleGroup = document.getElementById('langToggleGroup');
  const promptsTray = document.getElementById('suggestedPromptsTray');

  let currentLang = 'en'; // 'en', 'hi', or 'bn'

  // Language toggle handling
  if (langToggleGroup) {
    langToggleGroup.querySelectorAll('.lang-btn').forEach(btn => {
      btn.addEventListener('click', () => {
        langToggleGroup.querySelectorAll('.lang-btn').forEach(b => b.classList.remove('active'));
        btn.classList.add('active');
        currentLang = btn.getAttribute('data-lang') || 'en';
        updatePromptsLanguage(currentLang);
      });
    });
  }

  function updatePromptsLanguage(lang) {
    if (!promptsTray || !input) return;

    if (lang === 'hi') {
      input.placeholder = "अपने लक्षण या स्वास्थ्य संबंधी सवाल यहाँ लिखें (उदा. 'बुखार और खांसी', 'त्वचा विशेषज्ञ')...";
      promptsTray.innerHTML = `
        <span class="text-muted fw-semibold me-1" style="font-size: 0.78rem;">सुझाव:</span>
        <button type="button" class="prompt-chip" data-prompt="सिलीगुड़ी में त्वचा विशेषज्ञ (Dermatologist) खोजें">
          <i class="bi bi-hand-dots"></i> त्वचा विशेषज्ञ (Dermatologist)
        </button>
        <button type="button" class="prompt-chip" data-prompt="दांत के दर्द के लिए डेंटिस्ट खोजें">
          <i class="bi bi-bandaid"></i> डेंटिस्ट खोजें
        </button>
        <button type="button" class="prompt-chip" data-prompt="सिलीगुड़ी में 24/7 आपातकालीन अस्पताल">
          <i class="bi bi-hospital"></i> 24/7 अस्पताल (NBMCH)
        </button>
        <button type="button" class="prompt-chip" data-prompt="सीने में तेज दर्द और सांस लेने में तकलीफ">
          <i class="bi bi-exclamation-triangle-fill text-danger"></i> आपातकालीन छाती दर्द
        </button>
        <button type="button" class="prompt-chip" data-prompt="दो दिन से बुखार और सिरदर्द">
          <i class="bi bi-thermometer-half"></i> सामान्य चिकित्सक
        </button>
      `;
    } else {
      input.placeholder = "Type your symptoms or question (e.g. 'find a dermatologist near me', 'skin allergy')...";
      promptsTray.innerHTML = `
        <span class="text-muted fw-semibold me-1" style="font-size: 0.78rem;">Suggested:</span>
        <button type="button" class="prompt-chip" data-prompt="Find a dermatologist near me">
          <i class="bi bi-hand-dots"></i> Find a Dermatologist
        </button>
        <button type="button" class="prompt-chip" data-prompt="Emergency hospital near Matigara">
          <i class="bi bi-hospital"></i> Emergency Hospital
        </button>
        <button type="button" class="prompt-chip" data-prompt="Child doctor near Sevoke Road">
          <i class="bi bi-heart-pulse"></i> Child Doctor (Pediatrician)
        </button>
        <button type="button" class="prompt-chip" data-prompt="I have sudden acute chest pain and shortness of breath">
          <i class="bi bi-exclamation-triangle-fill text-danger"></i> Emergency Chest Pain
        </button>
        <button type="button" class="prompt-chip" data-prompt="24x7 pharmacy in Siliguri with paracetamol">
          <i class="bi bi-capsule"></i> 24x7 Pharmacy
        </button>
      `;
    }

    attachPromptChipListeners();
  }

  function attachPromptChipListeners() {
    if (!promptsTray) return;
    promptsTray.querySelectorAll('.prompt-chip').forEach(chip => {
      chip.addEventListener('click', () => {
        const promptText = chip.getAttribute('data-prompt');
        if (input && promptText) {
          input.value = promptText;
          form.dispatchEvent(new Event('submit'));
        }
      });
    });
  }

  attachPromptChipListeners();

  // Handle URL prefilled prompt (e.g. from index page click)
  const urlParams = new URLSearchParams(window.location.search);
  const initialPrompt = urlParams.get('prompt');
  if (initialPrompt && input) {
    input.value = initialPrompt;
    setTimeout(() => {
      form.dispatchEvent(new Event('submit'));
    }, 300);
  }

  // Clear Chat
  if (clearBtn) {
    clearBtn.addEventListener('click', () => {
      chatFlow.innerHTML = `
        <div class="chat-bubble-wrap chat-bubble-ai">
          <div class="chat-avatar-icon ai"><i class="bi bi-stars"></i></div>
          <div class="chat-bubble-content">
            <p class="mb-2 fw-semibold text-dark">Conversation cleared.</p>
            <p class="mb-0 text-secondary">How can I assist your Siliguri healthcare navigation today? Describe your symptoms or condition.</p>
          </div>
        </div>
      `;
      showToast('Chat history reset.', 'info', 2000);
    });
  }

  // Form submission
  if (form) {
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const userText = (input.value || '').trim();
      if (!userText) return;

      // Append user bubble
      appendUserBubble(userText);
      input.value = '';

      // Show typing indicator
      if (typingIndicator) typingIndicator.classList.remove('d-none');
      scrollChatToBottom();

      // Retrieve location context from window.MediNearLocation
      const loc = window.MediNearLocation ? window.MediNearLocation.get() : { locality: 'Siliguri', lat: null, lng: null };

      try {
        // Send request to Flask backend
        const response = await fetch('/api/ai-chat', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.getCsrfToken ? window.getCsrfToken() : ''
          },
          body: JSON.stringify({
            message: userText,
            language: currentLang,
            user_lat: loc.lat || null,
            user_lng: loc.lng || null,
            locality: loc.locality || 'Siliguri'
          })
        });

        if (!response.ok) {
          throw new Error(`HTTP error! status: ${response.status}`);
        }

        const data = await response.json();

        // Brief delay for natural conversational feel
        setTimeout(() => {
          if (typingIndicator) typingIndicator.classList.add('d-none');
          appendAssistantBubble(data);
          scrollChatToBottom();
        }, 350);

      } catch (err) {
        console.warn('Backend /api/ai-chat error, executing safe fallback engine:', err);
        setTimeout(() => {
          if (typingIndicator) typingIndicator.classList.add('d-none');
          const fallbackData = getOfflineTriageResponse(userText, currentLang);
          appendAssistantBubble(fallbackData);
          scrollChatToBottom();
        }, 350);
      }
    });
  }

  function appendUserBubble(text) {
    const bubble = document.createElement('div');
    bubble.className = 'chat-bubble-wrap chat-bubble-user';
    bubble.innerHTML = `
      <div class="chat-avatar-icon user"><i class="bi bi-person-fill"></i></div>
      <div class="chat-bubble-content">
        <p class="mb-0">${escapeHtml(text)}</p>
      </div>
    `;
    chatFlow.appendChild(bubble);
  }

  function appendAssistantBubble(data) {
    const bubble = document.createElement('div');
    bubble.className = 'chat-bubble-wrap chat-bubble-ai';

    let extraHtml = '';

    // Emergency red-flag alert
    if (data.is_emergency) {
      extraHtml += `
        <div class="red-flag-warning mt-3">
          <div class="d-flex align-items-center gap-2 mb-1 fw-bold text-danger">
            <i class="bi bi-exclamation-triangle-fill fs-5"></i>
            <span>URGENT MEDICAL ADVISORY</span>
          </div>
          <div style="font-size: 0.88rem;">${data.emergency_note || 'These symptoms may require immediate acute medical evaluation. Please do not wait for an online appointment.'}</div>
          <div class="mt-3 d-flex gap-2 flex-wrap">
            <a href="tel:108" class="btn btn-danger btn-sm"><i class="bi bi-telephone-fill"></i> Call Ambulance 108</a>
            <a href="/hospitals" class="btn btn-outline-danger btn-sm"><i class="bi bi-hospital"></i> Locate Siliguri Emergency Hospitals</a>
          </div>
        </div>
      `;
    }

    // Recommended specialty card
    if (data.recommended_specialty) {
      extraHtml += `
        <div class="ai-recommendation-card mt-3">
          <div>
            <div class="text-uppercase text-muted fw-bold" style="font-size: 0.72rem;">Suggested Medical Specialty</div>
            <div class="fw-bold text-dark fs-6">${data.recommended_specialty}</div>
            <div class="text-muted small">${data.specialty_reason || 'Matches your described health concern'}</div>
          </div>
          <a href="/doctors?specialty=${encodeURIComponent(data.recommended_specialty)}" class="btn btn-primary-teal btn-sm text-nowrap">
            <i class="bi bi-search"></i> View Doctors
          </a>
        </div>
      `;
    }

    // Matched Doctor in Siliguri
    if (data.doctor) {
      const doc = data.doctor;
      const distBadge = doc.distance_km ? `<span class="badge bg-light text-primary border"><i class="bi bi-geo-alt"></i> ~${parseFloat(doc.distance_km).toFixed(1)} km</span>` : '';
      extraHtml += `
        <div class="border rounded-3 p-3 bg-white shadow-sm mt-3">
          <div class="d-flex justify-content-between align-items-start mb-2">
            <div>
              <span class="badge bg-primary-subtle text-primary mb-1">${doc.specialty}</span>
              <h6 class="fw-bold text-dark mb-0">${doc.name}</h6>
              <div class="text-muted small">${doc.clinic}, ${doc.locality}, Siliguri</div>
            </div>
            ${distBadge}
          </div>
          <div class="d-flex align-items-center justify-content-between pt-2 border-top mt-2">
            <span class="text-muted small">Fee: <strong class="text-dark">${doc.fee || '₹500'}</strong></span>
            <div class="d-flex gap-2">
              <a href="${doc.directions_url}" target="_blank" rel="noopener noreferrer" class="btn btn-outline-secondary btn-sm py-1 px-2">
                <i class="bi bi-cursor-fill"></i> Route
              </a>
              <a href="/doctor/${doc.id}" class="btn btn-primary-teal btn-sm py-1 px-2">
                Book Slot
              </a>
            </div>
          </div>
        </div>
      `;
    }

    // Disclaimer note
    if (data.disclaimer) {
      extraHtml += `
        <div class="text-muted mt-2 pt-2 border-top small" style="font-size: 0.75rem;">
          <i class="bi bi-info-circle"></i> ${data.disclaimer}
        </div>
      `;
    }

    bubble.innerHTML = `
      <div class="chat-avatar-icon ai"><i class="bi bi-stars"></i></div>
      <div class="chat-bubble-content">
        <p class="mb-1 text-dark">${data.reply_text}</p>
        ${extraHtml}
      </div>
    `;

    chatFlow.appendChild(bubble);
  }

  function scrollChatToBottom() {
    chatFlow.scrollTop = chatFlow.scrollHeight;
  }

  function escapeHtml(string) {
    const div = document.createElement('div');
    div.innerText = string;
    return div.innerHTML;
  }

  /**
   * Safe offline triage fallback matching clinical rules
   */
  function getOfflineTriageResponse(text, lang) {
    const lower = text.toLowerCase();

    // Check emergency red flags
    if (lower.includes('chest pain') || lower.includes('heart attack') || lower.includes('shortness of breath') || lower.includes('छाती') || lower.includes('सांस')) {
      return {
        reply_text: lang === 'hi'
          ? "चेतावनी: सीने में तेज दर्द या सांस लेने में गंभीर तकलीफ आपातकालीन चिकित्सा स्थिति का संकेत हो सकती है।"
          : "Urgent: Acute chest pain, heaviness, or sudden shortness of breath can indicate a critical cardiovascular or pulmonary emergency.",
        recommended_specialty: "Cardiologist",
        specialty_reason: "Cardiovascular emergency evaluation required",
        is_emergency: true,
        emergency_note: "Please contact emergency response (108 / 112) or reach your nearest 24/7 hospital in Siliguri immediately.",
        disclaimer: "Informational assistance only. Does not diagnose or prescribe."
      };
    }

    // Skin / Dermatologist
    if (lower.includes('skin') || lower.includes('acne') || lower.includes('rash') || lower.includes('hair') || lower.includes('dermatolog') || lower.includes('त्वचा')) {
      return {
        reply_text: lang === 'hi'
          ? "त्वचा से जुड़े लक्षणों के लिए डर्मेटोलॉजिस्ट (त्वचा विशेषज्ञ) से परामर्श करना उचित है।"
          : "For symptoms involving skin allergies, rash, itching, or hair concerns, consulting a Dermatologist in Siliguri is recommended.",
        recommended_specialty: "Dermatologist",
        specialty_reason: "Dermatology & Skin Disorders",
        is_emergency: false,
        disclaimer: "Informational assistance only. Does not diagnose or prescribe."
      };
    }

    // Dental / Dentist
    if (lower.includes('tooth') || lower.includes('teeth') || lower.includes('gum') || lower.includes('dental') || lower.includes('दांत')) {
      return {
        reply_text: lang === 'hi'
          ? "दांतों या मसूड़ों के दर्द के लिए डेंटिस्ट (दंत चिकित्सक) की जाँच आवश्यक है।"
          : "For tooth pain, dental sensitivity, cavity or gum discomfort, a visit to a licensed Dentist in Siliguri is recommended.",
        recommended_specialty: "Dentist",
        specialty_reason: "Oral health & Dental Care",
        is_emergency: false,
        disclaimer: "Informational assistance only. Does not diagnose or prescribe."
      };
    }

    // Default: General Physician
    return {
      reply_text: lang === 'hi'
        ? "सामान्य लक्षणों (जैसे हल्का बुखार, कमजोरी, पेट दर्द) के लिए प्राथमिक परीक्षण हेतु जनरल फिजिशियन से शुरुआत करना सर्वोत्तम रहता है।"
        : "For general symptoms like fever, fatigue, or primary checkups, we recommend starting with a General Physician in Siliguri for comprehensive clinical evaluation.",
      recommended_specialty: "General Physician",
      specialty_reason: "Primary Care & Internal Medicine",
      is_emergency: false,
      disclaimer: "Informational assistance only. Does not diagnose or prescribe."
    };
  }
}
