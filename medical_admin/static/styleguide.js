const drawer=document.querySelector('#sample-drawer');
document.querySelector('[data-sample-drawer]').addEventListener('click',()=>drawer.showModal());
document.querySelector('[data-sample-confirm]').addEventListener('click',()=>document.querySelector('#sample-confirm').showModal());
document.querySelectorAll('[data-close]').forEach(button=>button.addEventListener('click',()=>button.closest('dialog').close()));
document.querySelector('[data-sample-toast]').addEventListener('click',()=>{const toast=document.querySelector('#sample-toast');toast.classList.remove('hidden');setTimeout(()=>toast.classList.add('hidden'),2500);});
