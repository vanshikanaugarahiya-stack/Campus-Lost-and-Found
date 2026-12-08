/**
 * College Lost & Found System - Client-Side Scripts & PWA Support
 */

document.addEventListener('DOMContentLoaded', function () {
    // 1. Auto-dismiss Bootstrap flash alerts after 6 seconds
    const alerts = document.querySelectorAll('.alert-dismissible');
    alerts.forEach(function (alert) {
        setTimeout(function () {
            try {
                const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
                bsAlert.close();
            } catch (e) {
                // Ignore if bootstrap is not yet loaded or element already removed
            }
        }, 6000);
    });

    // 2. Image upload preview & safe format validation
    const imageInput = document.getElementById('itemImageInput');
    const imagePreview = document.getElementById('imagePreview');
    const previewContainer = document.getElementById('imagePreviewContainer');

    function showImageError(message) {
        if (!imageInput) return;
        let errorBox = document.getElementById('imageValidationError');
        if (!errorBox) {
            errorBox = document.createElement('div');
            errorBox.id = 'imageValidationError';
            errorBox.className = 'text-danger small fw-semibold mt-1';
            imageInput.insertAdjacentElement('afterend', errorBox);
        }
        errorBox.textContent = message;
    }

    function clearImageError() {
        const errorBox = document.getElementById('imageValidationError');
        if (errorBox) {
            errorBox.remove();
        }
    }

    if (imageInput && imagePreview && previewContainer) {
        imageInput.addEventListener('change', function (e) {
            clearImageError();
            const file = e.target.files[0];
            if (file) {
                // Check file size (max 5MB)
                if (file.size > 5 * 1024 * 1024) {
                    showImageError('File is too large! Maximum allowed file size is 5MB.');
                    imageInput.value = '';
                    previewContainer.style.display = 'none';
                    return;
                }

                // Validate allowed safe image formats (JPG, JPEG, PNG, WEBP)
                const allowedExtensions = ['jpg', 'jpeg', 'png', 'webp'];
                const fileExt = file.name.split('.').pop().toLowerCase();
                const allowedMimes = ['image/jpeg', 'image/png', 'image/webp'];

                if (!allowedExtensions.includes(fileExt) && !allowedMimes.includes(file.type.toLowerCase())) {
                    showImageError('Invalid file format. Please select an allowed image file (JPG, JPEG, PNG, WEBP).');
                    imageInput.value = '';
                    previewContainer.style.display = 'none';
                    return;
                }

                const reader = new FileReader();
                reader.onload = function (event) {
                    imagePreview.src = event.target.result;
                    previewContainer.style.display = 'flex';
                };
                reader.readAsDataURL(file);
            } else {
                previewContainer.style.display = 'none';
            }
        });
    }

    // 3. Set today's local date as default and max date for date pickers (avoids UTC offset mismatch)
    const dateInput = document.getElementById('date_event');
    if (dateInput) {
        const now = new Date();
        const year = now.getFullYear();
        const month = String(now.getMonth() + 1).padStart(2, '0');
        const day = String(now.getDate()).padStart(2, '0');
        const todayLocal = `${year}-${month}-${day}`;

        dateInput.setAttribute('max', todayLocal);
        if (!dateInput.value) {
            dateInput.value = todayLocal;
        }
    }

    // 4. Quick filter active pill scrolling on mobile
    const activePill = document.querySelector('.category-pill.active');
    if (activePill && window.innerWidth < 768) {
        activePill.scrollIntoView({ behavior: 'smooth', block: 'nearest', inline: 'center' });
    }

    // 5. Progressive Web App (PWA) Install Prompt Handling
    let deferredInstallPrompt = null;
    const installBtn = document.getElementById('pwaInstallBtn');

    window.addEventListener('beforeinstallprompt', function (event) {
        event.preventDefault();
        deferredInstallPrompt = event;
        if (installBtn) {
            installBtn.classList.remove('d-none');
        }
    });

    if (installBtn) {
        installBtn.addEventListener('click', async function () {
            if (!deferredInstallPrompt) return;
            deferredInstallPrompt.prompt();
            await deferredInstallPrompt.userChoice;
            deferredInstallPrompt = null;
            installBtn.classList.add('d-none');
        });
    }

    window.addEventListener('appinstalled', function () {
        deferredInstallPrompt = null;
        if (installBtn) {
            installBtn.classList.add('d-none');
        }
    });
});

// 6. Register Service Worker for PWA support
if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
        navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function (err) {
            console.warn('Service Worker registration failed:', err);
        });
    });
}

/**
 * Confirm item deletion in Admin Dashboard
 */
function confirmItemDelete(itemId, itemTitle) {
    return confirm(`Are you sure you want to permanently delete report #${itemId} ("${itemTitle}")? This action cannot be undone.`);
}
