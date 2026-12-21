const VARIANTS = JSON.parse(document.getElementById('variants-data').textContent);
  const VARIANT_AXES = JSON.parse(document.getElementById('variant-axes-data').textContent);
  document.querySelectorAll('.variant-color-swatch').forEach(swatch => { swatch.style.backgroundColor = swatch.dataset.color; });
  function formatINR(val) {
    const n = parseFloat(val);
    if (isNaN(n)) return '₹' + val;
    return '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: 2 });
  }
  function selectVariant(id) {
    const v = VARIANTS.find(x => x.id === id);
    if (!v) return;
    document.getElementById('selected-variant-id').value = v.id;
    document.getElementById('variant-price').textContent = formatINR(v.price);
    document.getElementById('variant-sku').textContent = v.sku;
    document.querySelectorAll('.variant-axis').forEach(el => { if (v.option_values?.[el.dataset.axis]) el.value = v.option_values[el.dataset.axis]; });

    const cmp = document.getElementById('variant-compare-price');
    if (v.compare_at_price && parseFloat(v.compare_at_price) > parseFloat(v.price)) {
      cmp.textContent = formatINR(v.compare_at_price);
      cmp.hidden = false;
    } else {
      cmp.hidden = true;
    }

    const badge = document.getElementById('variant-stock-badge');
    const btn = document.getElementById('add-to-bag-btn');
    const qtyInput = document.getElementById('qty-input');
    if (v.in_stock) {
      badge.textContent = v.stock <= 3 ? `Only ${v.stock} left` : 'In Stock';
      btn.disabled = false;
      btn.textContent = 'Add to Bag';
      qtyInput.max = v.stock;
    } else {
      badge.textContent = 'Out of Stock';
      btn.disabled = true;
      btn.textContent = 'Sold Out';
    }

    document.querySelectorAll('.variant-btn').forEach(el => {
      const active = parseInt(el.dataset.variantId, 10) === id;
      el.classList.toggle('variant-btn-active', active);
      
      
      
      el.classList.toggle('variant-btn-inactive', !active);
    });
  }
  document.querySelectorAll('.variant-btn').forEach(el => el.addEventListener('click', () => selectVariant(Number(el.dataset.variantId))));
  const axisContainer = document.getElementById('variant-axis-selectors');
  document.querySelectorAll('.product-thumbnail').forEach(button => button.addEventListener('click', () => {
    const image = document.getElementById('main-product-image');
    image.src = button.dataset.imageSrc;
    if (button.dataset.imageSrcset) image.srcset = button.dataset.imageSrcset;
    else image.removeAttribute('srcset');
    image.removeAttribute('sizes');
  }));
  VARIANT_AXES.forEach(axis => {
    const values = [...new Set(VARIANTS.map(v => v.option_values?.[axis.code]).filter(Boolean))];
    if (values.length < 2) return;
    const label = document.createElement('label');
    label.textContent = axis.name;
    label.className = 'block text-xs font-semibold uppercase tracking-wider text-stone-700';
    const select = document.createElement('select');
    select.className = 'variant-axis mt-1 w-full rounded-md border border-stone-300 px-3 py-2';
    select.dataset.axis = axis.code;
    values.forEach(value => { const option = document.createElement('option'); option.value = value; option.textContent = value; select.appendChild(option); });
    select.addEventListener('change', () => {
      const selected = Object.fromEntries([...document.querySelectorAll('.variant-axis')].map(el => [el.dataset.axis, el.value]));
      const match = VARIANTS.find(v => Object.entries(selected).every(([key, value]) => v.option_values?.[key] === value));
      if (match) selectVariant(match.id);
    });
    axisContainer.append(label, select);
  });
  if (VARIANTS.length > 0) {
    selectVariant(VARIANTS[0].id);
  }
