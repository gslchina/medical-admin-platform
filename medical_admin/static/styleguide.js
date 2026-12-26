const drawer=document.querySelector('#sample-drawer');
document.querySelector('[data-sample-drawer]').addEventListener('click',()=>drawer.showModal());
document.querySelector('[data-sample-confirm]').addEventListener('click',()=>document.querySelector('#sample-confirm').showModal());
document.querySelectorAll('[data-close]').forEach(button=>button.addEventListener('click',()=>button.closest('dialog').close()));
const toast = document.querySelector('#sample-toast');
const required = document.querySelector('#sample-required');
const error = document.querySelector('#sample-error');
const fields = document.querySelector('#sample-fields');
let hideToast;
function announce(message) {
  clearTimeout(hideToast);
  toast.textContent = message;
  toast.classList.remove('hidden');
  hideToast = setTimeout(() => toast.classList.add('hidden'), 2500);
}
function validate() {
  const valid = Boolean(required.value.trim());
  required.setAttribute('aria-invalid', String(!valid));
  error.hidden = valid;
  return valid;
}
function startEdit() {
  fields.querySelector('input').focus();
}
required.addEventListener('input', validate);
document.querySelector('[data-sample-edit]').addEventListener('click', startEdit);
document.querySelector('[data-sample-toast]').addEventListener('click', startEdit);
document.querySelector('[data-sample-delete]').addEventListener('click', () => announce('确认完成，示例资料保留'));
document.querySelector('[data-sample-save]').addEventListener('click', () => {
  if (!validate()) required.focus();
  else announce('示例校验通过，未写入工作台');
});
document.querySelector('[data-sample-reset]').addEventListener('click', () => {
  for (const field of fields.querySelectorAll('input, textarea, select')) {
    if (field.tagName === 'SELECT') field.selectedIndex = 0;
    else field.value = field.defaultValue;
  }
  validate();
  announce('已恢复示例');
});
