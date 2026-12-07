document.addEventListener("DOMContentLoaded", () => {
    const formatRupiah = (num) => "Rp" + Math.round(num).toLocaleString("id-ID");

    // 1. Live Seat Selection & Live Price Calculation
    const seatForm = document.getElementById("seat-form");
    const countLabel = document.getElementById("selected-count");
    const listLabel = document.getElementById("selected-list");
    const subtotalEl = document.getElementById("live-subtotal");
    const discountRow = document.getElementById("discount-row");
    const discountEl = document.getElementById("live-discount");
    const totalEl = document.getElementById("live-total");
    const promoInput = document.getElementById("promo-input");
    const applyPromoBtn = document.getElementById("apply-promo-btn");
    const promoFeedback = document.getElementById("promo-feedback");

    if (seatForm && countLabel) {
        const seatInputs = Array.from(seatForm.querySelectorAll('input[name="seats"]'));
        const showtimeId = seatForm.dataset.showtimeId;
        const quoteUrl = seatForm.dataset.quoteUrl;

        const updateSummary = async (checkPromo = false) => {
            const selected = seatInputs.filter((input) => input.checked);
            const seatCodes = selected.map((el) => el.value);
            const localSubtotal = selected.reduce((acc, el) => acc + Number(el.dataset.price || 0), 0);

            countLabel.textContent = String(selected.length);
            if (listLabel) listLabel.textContent = seatCodes.length ? seatCodes.join(", ") : "-";
            if (subtotalEl) subtotalEl.textContent = formatRupiah(localSubtotal);
            if (totalEl) totalEl.textContent = formatRupiah(localSubtotal);

            seatInputs.forEach((input) => {
                input.closest(".seat-label")?.classList.toggle("seat-selected", input.checked);
            });

            const promoCode = promoInput ? promoInput.value.trim() : "";
            if (quoteUrl && seatCodes.length > 0 && (promoCode || checkPromo)) {
                try {
                    const res = await fetch(quoteUrl, {
                        method: "POST",
                        headers: { "Content-Type": "application/json" },
                        body: JSON.stringify({
                            showtime_id: showtimeId,
                            seats: seatCodes,
                            promo: promoCode
                        })
                    });
                    const data = await res.json();
                    if (data.ok) {
                        if (subtotalEl) subtotalEl.textContent = formatRupiah(data.subtotal);
                        if (data.discount > 0 && discountRow && discountEl) {
                            discountRow.style.display = "flex";
                            discountEl.textContent = "-" + formatRupiah(data.discount);
                            if (promoFeedback) {
                                promoFeedback.textContent = `Promo ${data.promo} diterapkan!`;
                                promoFeedback.style.color = "var(--green)";
                            }
                        } else if (discountRow) {
                            discountRow.style.display = "none";
                            if (promoFeedback && promoCode) {
                                promoFeedback.textContent = "Promo valid, belum memenuhi syarat minimum.";
                                promoFeedback.style.color = "var(--gold)";
                            } else if (promoFeedback) {
                                promoFeedback.textContent = "";
                            }
                        }
                        if (totalEl) totalEl.textContent = formatRupiah(data.total);
                    } else if (promoFeedback) {
                        if (discountRow) discountRow.style.display = "none";
                        promoFeedback.textContent = data.error || "Kode promo tidak valid.";
                        promoFeedback.style.color = "var(--red)";
                    }
                } catch (_err) {
                    // Fallback ke kalkulasi lokal jika offline
                }
            } else if (discountRow) {
                discountRow.style.display = "none";
                if (promoFeedback && !promoCode) promoFeedback.textContent = "";
            }
        };

        seatInputs.forEach((input) => {
            input.addEventListener("change", () => {
                const selected = seatInputs.filter((seat) => seat.checked);
                if (selected.length > 8) {
                    input.checked = false;
                    window.alert("Maksimal 8 kursi dalam satu transaksi.");
                }
                updateSummary(false);
            });
        });

        if (applyPromoBtn) {
            applyPromoBtn.addEventListener("click", () => {
                if (seatInputs.every((el) => !el.checked)) {
                    if (promoFeedback) {
                        promoFeedback.textContent = "Pilih kursi terlebih dahulu sebelum mengecek promo.";
                        promoFeedback.style.color = "var(--gold)";
                    }
                    return;
                }
                updateSummary(true);
            });
        }

        updateSummary(false);

        seatForm.addEventListener("submit", (event) => {
            if (seatInputs.every((input) => !input.checked)) {
                event.preventDefault();
                window.alert("Pilih minimal satu kursi terlebih dahulu.");
            }
        });
    }

    // 2. Live Movie Filter on Home Page
    const searchInput = document.getElementById("movie-search");
    const movieGrid = document.getElementById("movie-grid");
    if (searchInput && movieGrid) {
        const cards = Array.from(movieGrid.querySelectorAll(".movie-card"));
        searchInput.addEventListener("input", () => {
            const q = searchInput.value.trim().toLowerCase();
            cards.forEach((card) => {
                const hay = card.dataset.title || "";
                card.style.display = hay.includes(q) ? "" : "none";
            });
        });
    }

    // 3. Mobile Navigation Toggle
    const menuButton = document.querySelector(".mobile-menu-button");
    const navLinks = document.querySelector(".nav-links");
    if (menuButton && navLinks) {
        menuButton.addEventListener("click", () => {
            const isOpen = navLinks.classList.toggle("nav-open");
            menuButton.setAttribute("aria-expanded", String(isOpen));
        });
    }
});
