(() => {
    function setup() {
        const form = document.querySelector('#product_form');
        const manual = form?.querySelector('#id_stock')?.closest('fieldset');
        const group = form?.querySelector('#variants-group');
        if (!manual || !group || manual.querySelector('.errorlist, .errors')) return;

        const box = document.createElement('details');
        const label = document.createElement('summary');
        label.textContent = 'Manual inventory (products without variants)';
        label.style.cssText = 'cursor:pointer;padding:12px 0;font-weight:600;color:var(--link-fg)';
        box.append(label);
        manual.before(box);
        box.append(manual);
        const fields = [...manual.querySelectorAll('input')];
        box.open = manual.classList.contains('manual-existing') ||
            fields.some(el => el.value && el.value !== '0');

        function update() {
            const used = [...group.querySelectorAll('tr.form-row:not(.empty-form)')].some(row =>
                [...row.querySelectorAll('input[name$="-size"], input[name$="-color"]')]
                    .some(el => el.value.trim()));
            box.hidden = used && fields.every(el => el.validity.valid);
        }
        group.addEventListener('input', update);
        group.addEventListener('change', update);
        document.addEventListener('formset:added', update);
        document.addEventListener('formset:removed', () => queueMicrotask(update));
        window.addEventListener('pageshow', update);
        manual.addEventListener('invalid', () => {
            box.hidden = false;
            box.open = true;
        }, true);
        update();
    }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', setup);
    else setup();
})();
