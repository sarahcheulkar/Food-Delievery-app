// Cart functionality
let cart = [];

// Load cart from storage
function loadCart() {
    const stored = localStorage.getItem('cart');
    if (stored) {
        cart = JSON.parse(stored);
        updateCartBadge();
    }
}

// Save cart to storage
function saveCart() {
    localStorage.setItem('cart', JSON.stringify(cart));
    updateCartBadge();
}

// Update cart badge
function updateCartBadge() {
    const badge = document.querySelector('.cart-badge');
    if (badge) {
        const total = cart.reduce((sum, item) => sum + item.quantity, 0);
        badge.textContent = total;
        badge.style.display = total > 0 ? 'inline-block' : 'none';
    }
}

// Add to cart with animation
function addToCart(item) {
    const existing = cart.find(i => i.id === item.id);
    
    if (existing) {
        existing.quantity += 1;
    } else {
        cart.push({...item, quantity: 1});
    }
    
    saveCart();
    showNotification('Added to cart!', 'success');
    
    // Animation
    const btn = event.target;
    btn.style.transform = 'scale(1.2)';
    setTimeout(() => {
        btn.style.transform = 'scale(1)';
    }, 200);
}

// Remove from cart
function removeFromCart(itemId) {
    cart = cart.filter(item => item.id !== itemId);
    saveCart();
    renderCart();
}

// Update quantity
function updateQuantity(itemId, change) {
    const item = cart.find(i => i.id === itemId);
    if (item) {
        item.quantity += change;
        if (item.quantity <= 0) {
            removeFromCart(itemId);
        } else {
            saveCart();
            renderCart();
        }
    }
}

// Render cart
function renderCart() {
    const container = document.getElementById('cart-items');
    const totalEl = document.getElementById('cart-total');
    
    if (!container) return;
    
    if (cart.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <p>Your cart is empty</p>
                <a href="/" class="btn btn-primary">Browse Restaurants</a>
            </div>
        `;
        if (totalEl) totalEl.textContent = '0.00';
        return;
    }
    
    let html = '';
    let total = 0;
    
    cart.forEach(item => {
        const itemTotal = item.price * item.quantity;
        total += itemTotal;
        
        html += `
            <div class="cart-item">
                <div class="cart-item-info">
                    <img src="${item.image}" alt="${item.name}">
                    <div>
                        <h3>${item.name}</h3>
                        <p>$${item.price.toFixed(2)}</p>
                    </div>
                </div>
                <div class="quantity-controls">
                    <button class="quantity-btn" onclick="updateQuantity(${item.id}, -1)">−</button>
                    <span>${item.quantity}</span>
                    <button class="quantity-btn" onclick="updateQuantity(${item.id}, 1)">+</button>
                </div>
                <div>
                    <strong>$${itemTotal.toFixed(2)}</strong>
                </div>
                <button class="btn btn-danger" onclick="removeFromCart(${item.id})">Remove</button>
            </div>
        `;
    });
    
    container.innerHTML = html;
    if (totalEl) totalEl.textContent = total.toFixed(2);
}

// Checkout
async function checkout() {
    if (cart.length === 0) {
        showNotification('Your cart is empty', 'error');
        return;
    }
    
    const restaurantId = cart[0].restaurant_id;
    const total = cart.reduce((sum, item) => sum + (item.price * item.quantity), 0);
    
    try {
        const response = await fetch('/checkout', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                items: cart,
                restaurant_id: restaurantId,
                total: total
            })
        });
        
        const data = await response.json();
        
        if (data.success) {
            cart = [];
            saveCart();
            showNotification('Order placed successfully!', 'success');
            setTimeout(() => {
                window.location.href = '/orders';
            }, 1500);
        } else {
            showNotification(data.message || 'Checkout failed', 'error');
        }
    } catch (error) {
        showNotification('Error placing order', 'error');
    }
}

// Search functionality
let searchTimeout;

function setupSearch() {
    const searchInput = document.getElementById('search-input');
    const cuisineFilter = document.getElementById('cuisine-filter');
    const ratingFilter = document.getElementById('rating-filter');
    
    if (searchInput) {
        searchInput.addEventListener('input', debounceSearch);
    }
    
    if (cuisineFilter) {
        cuisineFilter.addEventListener('change', performSearch);
    }
    
    if (ratingFilter) {
        ratingFilter.addEventListener('change', performSearch);
    }
}

function debounceSearch() {
    clearTimeout(searchTimeout);
    searchTimeout = setTimeout(performSearch, 300);
}

async function performSearch() {
    const query = document.getElementById('search-input')?.value || '';
    const cuisine = document.getElementById('cuisine-filter')?.value || '';
    const rating = document.getElementById('rating-filter')?.value || '';
    
    const params = new URLSearchParams();
    if (query) params.append('q', query);
    if (cuisine) params.append('cuisine', cuisine);
    if (rating) params.append('rating', rating);
    
    try {
        const response = await fetch(`/api/search?${params}`);
        const restaurants = await response.json();
        renderRestaurants(restaurants);
    } catch (error) {
        console.error('Search error:', error);
    }
}

function renderRestaurants(restaurants) {
    const container = document.getElementById('restaurants-grid');
    if (!container) return;
    
    if (restaurants.length === 0) {
        container.innerHTML = `
            <div class="empty-state">
                <p>No restaurants found</p>
            </div>
        `;
        return;
    }
    
    let html = '';
    restaurants.forEach(restaurant => {
        html += `
            <div class="card">
                <img src="${restaurant.image}" alt="${restaurant.name}" class="card-img">
                <div class="card-body">
                    <h3 class="card-title">${restaurant.name}</h3>
                    <p class="card-text">${restaurant.cuisine}</p>
                    <div class="card-footer">
                        <div class="rating">
                            <span class="stars">★</span>
                            <span>${restaurant.rating}</span>
                        </div>
                        <a href="/restaurant/${restaurant.id}" class="btn btn-primary">View Menu</a>
                    </div>
                </div>
            </div>
        `;
    });
    
    container.innerHTML = html;
}

// Drag and drop for menu items
function setupDragAndDrop() {
    const menuItems = document.querySelectorAll('.menu-item');
    const cartDropZone = document.getElementById('cart-drop-zone');
    
    menuItems.forEach(item => {
        item.draggable = true;
        
        item.addEventListener('dragstart', (e) => {
            item.classList.add('dragging');
            const itemData = {
                id: parseInt(item.dataset.id),
                name: item.dataset.name,
                price: parseFloat(item.dataset.price),
                image: item.dataset.image,
                restaurant_id: parseInt(item.dataset.restaurantId)
            };
            e.dataTransfer.setData('text/plain', JSON.stringify(itemData));
        });
        
        item.addEventListener('dragend', () => {
            item.classList.remove('dragging');
        });
    });
    
    if (cartDropZone) {
        cartDropZone.addEventListener('dragover', (e) => {
            e.preventDefault();
            cartDropZone.classList.add('drag-over');
        });
        
        cartDropZone.addEventListener('dragleave', () => {
            cartDropZone.classList.remove('drag-over');
        });
        
        cartDropZone.addEventListener('drop', (e) => {
            e.preventDefault();
            cartDropZone.classList.remove('drag-over');
            
            const itemData = JSON.parse(e.dataTransfer.getData('text/plain'));
            addToCart(itemData);
        });
    }
}

// Order status tracking
function updateOrderStatus(orderId, currentStatus) {
    const statuses = ['Pending', 'Preparing', 'Out for Delivery', 'Delivered'];
    const currentIndex = statuses.indexOf(currentStatus);
    
    const steps = document.querySelectorAll('.step');
    const progressLine = document.querySelector('.progress-line');
    
    if (steps.length > 0 && progressLine) {
        steps.forEach((step, index) => {
            if (index <= currentIndex) {
                step.classList.add('completed');
            }
            if (index === currentIndex) {
                step.classList.add('active');
            }
        });
        
        const progressPercent = (currentIndex / (statuses.length - 1)) * 100;
        progressLine.style.width = `${progressPercent}%`;
    }
}

// Review submission
function setupReviewForm() {
    const form = document.getElementById('review-form');
    const stars = document.querySelectorAll('.star-rating .star');
    let selectedRating = 0;
    
    if (stars.length > 0) {
        stars.forEach((star, index) => {
            star.addEventListener('click', () => {
                selectedRating = index + 1;
                updateStars(selectedRating);
                document.getElementById('rating-input').value = selectedRating;
            });
            
            star.addEventListener('mouseenter', () => {
                updateStars(index + 1);
            });
        });
        
        document.querySelector('.star-rating')?.addEventListener('mouseleave', () => {
            updateStars(selectedRating);
        });
    }
    
    function updateStars(rating) {
        stars.forEach((star, index) => {
            if (index < rating) {
                star.textContent = '★';
                star.style.color = '#ffd700';
            } else {
                star.textContent = '☆';
                star.style.color = '#ddd';
            }
        });
    }
}

// Notification system
function showNotification(message, type = 'success') {
    const notification = document.createElement('div');
    notification.className = `alert alert-${type}`;
    notification.textContent = message;
    notification.style.position = 'fixed';
    notification.style.top = '20px';
    notification.style.right = '20px';
    notification.style.zIndex = '3000';
    notification.style.minWidth = '250px';
    
    document.body.appendChild(notification);
    
    setTimeout(() => {
        notification.style.animation = 'fadeOut 0.3s';
        setTimeout(() => {
            notification.remove();
        }, 300);
    }, 3000);
}

// Modal functionality
function openModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) {
        modal.classList.add('active');
    }
}

function closeModal(modalId) {
    const modal = document.getElementById(modalId);
    if (modal) {
        modal.classList.remove('active');
    }
}

// Form validation
function validateForm(formId) {
    const form = document.getElementById(formId);
    if (!form) return true;
    
    const inputs = form.querySelectorAll('input[required], select[required], textarea[required]');
    let isValid = true;
    
    inputs.forEach(input => {
        if (!input.value.trim()) {
            input.style.borderColor = 'var(--danger)';
            isValid = false;
        } else {
            input.style.borderColor = '#ddd';
        }
    });
    
    if (!isValid) {
        showNotification('Please fill in all required fields', 'error');
    }
    
    return isValid;
}

// Admin analytics charts
function renderAnalyticsChart(canvasId, data, label) {
    const canvas = document.getElementById(canvasId);
    if (!canvas) return;
    
    const ctx = canvas.getContext('2d');
    const width = canvas.width;
    const height = canvas.height;
    const padding = 40;
    
    // Clear canvas
    ctx.clearRect(0, 0, width, height);
    
    if (!data || data.length === 0) {
        ctx.fillStyle = '#666';
        ctx.font = '16px Arial';
        ctx.textAlign = 'center';
        ctx.fillText('No data available', width / 2, height / 2);
        return;
    }
    
    // Find max value
    const maxValue = Math.max(...data.map(d => d.value));
    const barWidth = (width - padding * 2) / data.length;
    
    // Draw bars
    data.forEach((item, index) => {
        const barHeight = (item.value / maxValue) * (height - padding * 2);
        const x = padding + index * barWidth;
        const y = height - padding - barHeight;
        
        // Bar
        ctx.fillStyle = '#ff6b35';
        ctx.fillRect(x + 5, y, barWidth - 10, barHeight);
        
        // Label
        ctx.fillStyle = '#333';
        ctx.font = '12px Arial';
        ctx.textAlign = 'center';
        ctx.fillText(item.label, x + barWidth / 2, height - padding + 20);
        
        // Value
        ctx.fillText(item.value, x + barWidth / 2, y - 5);
    });
}

// Owner dashboard functions
async function updateOrderStatus(orderId, newStatus) {
    try {
        const formData = new FormData();
        formData.append('status', newStatus);
        
        const response = await fetch(`/owner/order/update/${orderId}`, {
            method: 'POST',
            body: formData
        });
        
        if (response.ok) {
            showNotification('Order status updated', 'success');
            setTimeout(() => location.reload(), 1000);
        } else {
            showNotification('Failed to update status', 'error');
        }
    } catch (error) {
        showNotification('Error updating status', 'error');
    }
}

// Admin functions
async function toggleRestaurant(restaurantId) {
    try {
        const response = await fetch(`/admin/restaurant/toggle/${restaurantId}`, {
            method: 'POST'
        });
        
        if (response.ok) {
            showNotification('Restaurant status updated', 'success');
            setTimeout(() => location.reload(), 1000);
        } else {
            showNotification('Failed to update restaurant', 'error');
        }
    } catch (error) {
        showNotification('Error updating restaurant', 'error');
    }
}

async function deleteReview(reviewId) {
    if (!confirm('Are you sure you want to delete this review?')) {
        return;
    }
    
    try {
        const response = await fetch(`/admin/review/delete/${reviewId}`, {
            method: 'POST'
        });
        
        if (response.ok) {
            showNotification('Review deleted', 'success');
            setTimeout(() => location.reload(), 1000);
        } else {
            showNotification('Failed to delete review', 'error');
        }
    } catch (error) {
        showNotification('Error deleting review', 'error');
    }
}

// Real-time order status updates (simulated)
function startOrderTracking(orderId, currentStatus) {
    const statuses = ['Pending', 'Preparing', 'Out for Delivery', 'Delivered'];
    let statusIndex = statuses.indexOf(currentStatus);
    
    updateOrderStatus(orderId, currentStatus);
    
    // Simulate status updates every 10 seconds (for demo purposes)
    const interval = setInterval(() => {
        if (statusIndex < statuses.length - 1) {
            statusIndex++;
            updateOrderStatus(orderId, statuses[statusIndex]);
        } else {
            clearInterval(interval);
        }
    }, 10000);
}

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    loadCart();
    setupSearch();
    setupDragAndDrop();
    setupReviewForm();
    
    // Auto-dismiss alerts
    setTimeout(() => {
        document.querySelectorAll('.alert').forEach(alert => {
            alert.style.animation = 'fadeOut 0.3s';
            setTimeout(() => alert.remove(), 300);
        });
    }, 5000);
    
    // Track order status if on order detail page
    const orderStatusEl = document.querySelector('[data-order-status]');
    if (orderStatusEl) {
        const orderId = orderStatusEl.dataset.orderId;
        const status = orderStatusEl.dataset.orderStatus;
        updateOrderStatus(orderId, status);
    }
});

// Smooth scroll
document.querySelectorAll('a[href^="#"]').forEach(anchor => {
    anchor.addEventListener('click', function (e) {
        e.preventDefault();
        const target = document.querySelector(this.getAttribute('href'));
        if (target) {
            target.scrollIntoView({
                behavior: 'smooth',
                block: 'start'
            });
        }
    });
});

// Back to top button
const backToTopBtn = document.createElement('button');
backToTopBtn.innerHTML = '↑';
backToTopBtn.className = 'back-to-top';
backToTopBtn.style.cssText = `
    position: fixed;
    bottom: 30px;
    right: 30px;
    width: 50px;
    height: 50px;
    border-radius: 50%;
    background: var(--primary);
    color: white;
    border: none;
    font-size: 24px;
    cursor: pointer;
    display: none;
    z-index: 1000;
    box-shadow: var(--shadow-lg);
    transition: all 0.3s;
`;

document.body.appendChild(backToTopBtn);

window.addEventListener('scroll', () => {
    if (window.pageYOffset > 300) {
        backToTopBtn.style.display = 'block';
    } else {
        backToTopBtn.style.display = 'none';
    }
});

backToTopBtn.addEventListener('click', () => {
    window.scrollTo({
        top: 0,
        behavior: 'smooth'
    });
});

// Add fade-out animation to CSS
const style = document.createElement('style');
style.textContent = `
    @keyframes fadeOut {
        from { opacity: 1; }
        to { opacity: 0; }
    }
`;
document.head.appendChild(style);