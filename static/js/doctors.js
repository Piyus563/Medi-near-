/**
 * MediNear AI — Smart Healthcare & Doctor Finder
 * Doctors Listing & Client Filtering Script (doctors.js)
 */

document.addEventListener('DOMContentLoaded', () => {
  initDoctorFiltersAndSort();
});

function initDoctorFiltersAndSort() {
  const grid = document.getElementById('doctorsCardGrid');
  if (!grid) return;

  const items = Array.from(grid.querySelectorAll('.doctor-listing-item'));
  const sortSelector = document.getElementById('sortSelector');
  const searchInput = document.getElementById('searchKeyword');
  const specialtyFilter = document.getElementById('specialtyFilter');
  const cityInput = document.getElementById('localityFilter') || document.getElementById('cityFilter');
  const emptyState = document.getElementById('noDoctorsEmptyState');
  const resultsCount = document.getElementById('resultsCount');
  const loadingSpinner = document.getElementById('doctorsLoadingSpinner');
  const btnViewList = document.getElementById('btnViewList');
  const btnViewMap = document.getElementById('btnViewMap');
  const mapWrap = document.getElementById('doctorsMapContainerWrap');
  let doctorsMap = null;
  let doctorsLayer = null;

  function renderDoctorsMap() {
    if (!mapWrap || typeof L === 'undefined') return;
    if (!doctorsMap) {
      doctorsMap = L.map('doctorsMapView').setView([26.7271, 88.4312], 12);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap contributors'
      }).addTo(doctorsMap);
      doctorsLayer = L.layerGroup().addTo(doctorsMap);
    }
    doctorsLayer.clearLayers();
    const bounds = [];
    items.forEach(item => {
      if (item.classList.contains('d-none')) return;
      const lat = parseFloat(item.getAttribute('data-lat'));
      const lng = parseFloat(item.getAttribute('data-lng'));
      const id = item.getAttribute('data-id');
      const name = item.getAttribute('data-raw-name') || 'Doctor';
      const spec = item.getAttribute('data-specialty') || '';
      const clinic = item.getAttribute('data-clinic') || 'Siliguri Clinic';
      const fee = item.getAttribute('data-fee') || '500';
      if (!lat || !lng) return;
      const marker = L.marker([lat, lng]);
      marker.bindPopup(`
        <div style="min-width:210px;">
          <span class="badge bg-primary-subtle text-primary mb-1">${spec}</span>
          <h6 class="fw-bold mb-1">${name}</h6>
          <div class="small text-muted mb-2">${clinic} &bull; ₹${fee} OPD</div>
          <div class="d-flex gap-2">
            <a href="/doctor/${id}" class="btn btn-outline-teal btn-sm py-0 px-2">Profile</a>
            <a href="/doctor/${id}#book" class="btn btn-primary-teal btn-sm py-0 px-2 text-white">Book</a>
          </div>
        </div>
      `);
      doctorsLayer.addLayer(marker);
      bounds.push([lat, lng]);
    });
    setTimeout(() => {
      doctorsMap.invalidateSize();
      if (bounds.length > 0) {
        doctorsMap.fitBounds(bounds, { padding: [30, 30], maxZoom: 14 });
      }
    }, 80);
  }

  if (btnViewList && btnViewMap && mapWrap) {
    btnViewList.addEventListener('click', () => {
      btnViewList.classList.add('active');
      btnViewMap.classList.remove('active');
      mapWrap.classList.add('d-none');
      grid.classList.remove('d-none');
    });
    btnViewMap.addEventListener('click', () => {
      btnViewMap.classList.add('active');
      btnViewList.classList.remove('active');
      grid.classList.add('d-none');
      mapWrap.classList.remove('d-none');
      renderDoctorsMap();
    });
  }

  function applyFiltersAndSort() {
    const query = (searchInput?.value || '').trim().toLowerCase();
    const specialty = (specialtyFilter?.value || '').trim();
    const city = (cityInput?.value || '').trim().toLowerCase();
    const sortVal = sortSelector?.value || 'distance_asc';

    let visibleCount = 0;

    items.forEach(item => {
      const name = item.getAttribute('data-name') || '';
      const docSpecialty = item.getAttribute('data-specialty') || '';
      const docCity = item.getAttribute('data-city') || '';
      const docLocality = (item.getAttribute('data-locality') || '').toLowerCase();

      const matchQuery = !query || name.includes(query) || docSpecialty.toLowerCase().includes(query);
      const matchSpecialty = !specialty || docSpecialty === specialty;
      const matchCity = !city || city.includes('current location') || city.includes('near you') || docCity.includes(city) || docLocality.includes(city);

      if (matchQuery && matchSpecialty && matchCity) {
        item.classList.remove('d-none');
        visibleCount++;
      } else {
        item.classList.add('d-none');
      }
    });

    // Update count display
    if (resultsCount) {
      resultsCount.textContent = visibleCount;
    }

    // Toggle empty state
    if (emptyState) {
      if (visibleCount === 0) {
        emptyState.classList.remove('d-none');
      } else {
        emptyState.classList.add('d-none');
      }
    }

    // Sort visible items
    items.sort((a, b) => {
      const distA = parseFloat(a.getAttribute('data-distance')) || 0;
      const distB = parseFloat(b.getAttribute('data-distance')) || 0;
      const ratingA = parseFloat(a.getAttribute('data-rating')) || 0;
      const ratingB = parseFloat(b.getAttribute('data-rating')) || 0;
      const expA = parseInt(a.getAttribute('data-experience')) || 0;
      const expB = parseInt(b.getAttribute('data-experience')) || 0;
      const feeA = parseInt(a.getAttribute('data-fee')) || 99999;
      const feeB = parseInt(b.getAttribute('data-fee')) || 99999;

      switch (sortVal) {
        case 'distance_asc':
          return distA - distB;
        case 'rating_desc':
          return ratingB - ratingA;
        case 'experience_desc':
          return expB - expA;
        case 'fee_asc':
          return feeA - feeB;
        case 'fee_desc':
          return feeB - feeA;
        default:
          return 0;
      }
    });

    // Re-append sorted elements to the DOM
    items.forEach(item => grid.appendChild(item));

    if (mapWrap && !mapWrap.classList.contains('d-none')) {
      renderDoctorsMap();
    }
  }

  // Live filter event listeners
  if (sortSelector) {
    sortSelector.addEventListener('change', () => {
      if (loadingSpinner) {
        loadingSpinner.classList.remove('d-none');
        grid.style.opacity = '0.5';
        setTimeout(() => {
          applyFiltersAndSort();
          loadingSpinner.classList.add('d-none');
          grid.style.opacity = '1';
        }, 150);
      } else {
        applyFiltersAndSort();
      }
    });
  }

  if (searchInput) {
    searchInput.addEventListener('input', applyFiltersAndSort);
  }

  if (specialtyFilter) {
    specialtyFilter.addEventListener('change', applyFiltersAndSort);
  }

  if (cityInput) {
    cityInput.addEventListener('input', applyFiltersAndSort);
  }

  // Multi-Factor Smart AI Doctor Matcher Modal
  const matchForm = document.getElementById('smartDoctorMatchForm');
  const matchResultsBox = document.getElementById('smartMatchResultsContainer');
  const matchCountBadge = document.getElementById('smartMatchCountBadge');
  const matchedList = document.getElementById('smartMatchedList');
  const btnRunMatch = document.getElementById('btnRunSmartDoctorMatch');

  if (matchForm) {
    matchForm.addEventListener('submit', async (e) => {
      e.preventDefault();
      const symptoms = document.getElementById('matchSymptoms')?.value.trim();
      const language = document.getElementById('matchLanguage')?.value || 'Hindi';
      const budget = parseFloat(document.getElementById('matchMaxBudget')?.value) || 1000;

      if (!symptoms) return;

      btnRunMatch.disabled = true;
      btnRunMatch.innerHTML = '<span class="spinner-border spinner-border-sm me-1"></span> Matching Top Specialists...';

      let lat = 26.7271;
      let lng = 88.3953;
      let locality = 'Sevoke Road, Siliguri';
      if (window.MediNearLocation && window.MediNearLocation.get) {
        const loc = window.MediNearLocation.get();
        if (loc.lat) lat = loc.lat;
        if (loc.lng) lng = loc.lng;
        if (loc.locality) locality = loc.locality;
      }

      try {
        const res = await fetch('/api/doctors/smart-match', {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': window.getCsrfToken ? window.getCsrfToken() : ''
          },
          body: JSON.stringify({
            symptoms: symptoms,
            preferred_language: language,
            max_budget: budget,
            latitude: lat,
            longitude: lng,
            locality: locality
          })
        });

        const data = await res.json();
        btnRunMatch.disabled = false;
        btnRunMatch.innerHTML = '<i class="bi bi-search-heart me-1"></i> Match Top Specialists';

        if (!data.success) {
          alert(data.error || 'Matching failed.');
          return;
        }

        renderMatchedDoctors(data.doctors || []);
      } catch (err) {
        btnRunMatch.disabled = false;
        btnRunMatch.innerHTML = '<i class="bi bi-search-heart me-1"></i> Match Top Specialists';
        console.error('Doctor match error:', err);
      }
    });
  }

  function renderMatchedDoctors(docs) {
    if (!matchResultsBox || !matchedList) return;

    if (docs.length === 0) {
      matchedList.innerHTML = '<div class="alert alert-info small">No matching specialists found for this symptom description. Try broadening your budget or terms.</div>';
    } else {
      matchCountBadge.textContent = `${docs.length} Matches Found`;
      matchedList.innerHTML = docs.map(d => `
        <div class="border rounded-3 p-3 bg-white shadow-sm">
          <div class="d-flex justify-content-between align-items-start mb-1">
            <div>
              <span class="badge bg-primary-subtle text-primary mb-1">${d.specialty}</span>
              <h6 class="fw-bold text-dark mb-0">${d.name}</h6>
              <div class="text-muted small">${d.clinic_name}, ${d.locality}, Siliguri</div>
            </div>
            <div class="text-end">
              <span class="badge bg-warning text-dark fw-bold fs-6">
                ⭐ ${d.match_score || 95}% Match
              </span>
              <div class="text-muted small">₹${d.consultation_fee} OPD</div>
            </div>
          </div>

          <!-- Explainability Badges -->
          <div class="p-2 bg-light rounded-2 mt-2 border" style="font-size: 0.78rem;">
            <div class="fw-semibold text-teal mb-1"><i class="bi bi-lightbulb-fill me-1 text-warning"></i> Why this doctor matches:</div>
            <div class="text-secondary">${(d.match_reasons || []).join(' &bull; ')}</div>
          </div>

          <div class="d-flex justify-content-between align-items-center pt-2 mt-2 border-top">
            <span class="badge bg-light text-dark border"><i class="bi bi-translate"></i> Speaks ${d.languages.join(', ')}</span>
            <div class="d-flex gap-2">
              <a href="/doctor/${d.id}" class="btn btn-outline-teal btn-sm py-1 px-3">Profile</a>
              <a href="/doctor/${d.id}#book" class="btn btn-primary-teal btn-sm py-1 px-3">Book Slot</a>
            </div>
          </div>
        </div>
      `).join('');
    }

    matchResultsBox.classList.remove('d-none');
    matchResultsBox.scrollIntoView({ behavior: 'smooth' });
  }
}
