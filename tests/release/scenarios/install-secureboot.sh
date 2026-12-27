# limit=9000
# The installation and the first start with Secure Boot on (emulated without KVM: slow).
scenario() {
  device secureboot BROKER=10.0.2.2
  healthy secureboot
  vm_off 600
}
