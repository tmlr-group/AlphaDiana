/* Trusted post-exec guard, never loaded into the credential-owning controller.
 * libseccomp's stable v2 ABI is declared here so runtime installations do not
 * need development headers or an unversioned linker symlink. ABI reference:
 * https://github.com/seccomp/libseccomp/blob/v2.5.3/include/seccomp.h.in
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <linux/audit.h>
#include <sched.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/prctl.h>
#include <unistd.h>

struct argument_comparison {
    unsigned int arg;
    int op;
    uint64_t datum_a;
    uint64_t datum_b;
};

static void *(*filter_init)(uint32_t);
static int (*filter_attribute)(void *, int, uint32_t);
static int (*syscall_number)(const char *);
static int (*filter_rule)(void *, uint32_t, int, unsigned int,
                          const struct argument_comparison *);
static int (*filter_load)(void *);
static void (*filter_release)(void *);
static uint32_t (*native_arch)(void);

#define ALLOW 0x7fff0000U
#define ERRNO_ACTION(value) (0x00050000U | (value))
#define EQUAL 4
#define MASKED_EQUAL 7
#define THREAD_SYNC_ATTRIBUTE 4
#define LOAD_FUNCTION(destination, name) do { \
    void *address = dlsym(library, name); \
    _Static_assert(sizeof(destination) == sizeof(address), "Unsupported dlsym ABI"); \
    memcpy(&(destination), &address, sizeof(address)); \
} while (0)

static void fail(void) {
    static const char message[] = "Linux sandbox seccomp initialization failed\n";
    ssize_t reported = write(STDERR_FILENO, message, sizeof(message) - 1);
    (void)reported;
    _exit(125);
}

static void add_rule(void *context, const char *name, uint32_t action,
                     unsigned int count, const struct argument_comparison *arguments,
                     int required) {
    int number = syscall_number(name);
    if (number < 0) {
        if (required) fail();
        return; /* An unknown allowed syscall remains denied by default. */
    }
    if (filter_rule(context, action, number, count, arguments) != 0) fail();
}

__attribute__((constructor)) static void restrict_worker(void) {
    void *library = dlopen("libseccomp.so.2", RTLD_NOW | RTLD_LOCAL);
    if (!library) fail();
    LOAD_FUNCTION(filter_init, "seccomp_init");
    LOAD_FUNCTION(filter_attribute, "seccomp_attr_set");
    LOAD_FUNCTION(syscall_number, "seccomp_syscall_resolve_name");
    LOAD_FUNCTION(filter_rule, "seccomp_rule_add_array");
    LOAD_FUNCTION(filter_load, "seccomp_load");
    LOAD_FUNCTION(filter_release, "seccomp_release");
    LOAD_FUNCTION(native_arch, "seccomp_arch_native");
    if (!filter_init || !filter_attribute || !syscall_number || !filter_rule ||
        !filter_load || !filter_release || !native_arch) fail();
    /* These are the two ABIs whose clone argument position this policy supports. */
    uint32_t architecture = native_arch();
    if (architecture != AUDIT_ARCH_X86_64 && architecture != AUDIT_ARCH_AARCH64) fail();
    if (prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0) fail();
    void *context = filter_init(ERRNO_ACTION(EPERM));
    if (!context || filter_attribute(context, THREAD_SYNC_ATTRIBUTE, 1) != 0) fail();

    /* Filesystem authority comes exclusively from readonly namespace mounts and
     * the single scratch mount. Everything absent from this list stays denied,
     * including new syscall families unknown to this libseccomp version.
     */
    static const char *allowed[] = {
        "read", "write", "readv", "writev", "pread64", "pwrite64", "preadv", "pwritev",
        "preadv2", "pwritev2", "open", "openat", "openat2", "creat", "close", "close_range",
        "lseek", "stat", "fstat", "lstat", "newfstatat", "statx", "statfs", "fstatfs",
        "statfs64", "fstatfs64", "access", "faccessat", "faccessat2", "getdents", "getdents64",
        "readlink", "readlinkat", "fcntl", "fcntl64", "flock", "dup", "dup2", "dup3",
        "pipe", "pipe2", "fsync", "fdatasync", "sync_file_range", "fallocate",
        "truncate", "ftruncate", "getcwd", "chdir", "fchdir", "umask", "chmod", "fchmod",
        "fchmodat", "fchmodat2", "chown", "fchown", "lchown", "fchownat", "mkdir", "mkdirat",
        "rmdir", "unlink", "unlinkat", "rename", "renameat", "renameat2", "link", "linkat",
        "symlink", "symlinkat", "utime", "utimes", "futimesat", "utimensat", "copy_file_range",
        "sendfile", "sendfile64", "getxattr", "lgetxattr", "fgetxattr", "listxattr",
        "llistxattr", "flistxattr", "setxattr", "lsetxattr", "fsetxattr", "removexattr",
        "lremovexattr", "fremovexattr", "mmap", "mmap2", "mprotect", "munmap", "mremap",
        "madvise", "msync", "mincore", "brk", "mlock", "mlock2", "munlock", "mlockall",
        "munlockall", "membarrier", "getrandom", "getpid", "getppid", "gettid", "getuid",
        "geteuid", "getgid", "getegid", "getresuid", "getresgid", "getgroups", "getpgrp",
        "getpgid", "getsid", "uname", "sysinfo", "getrusage", "getrlimit", "ugetrlimit",
        "setrlimit", "getpriority", "sched_getaffinity", "sched_getparam", "sched_getscheduler",
        "sched_get_priority_max", "sched_get_priority_min", "sched_rr_get_interval", "sched_yield",
        "clock_gettime", "clock_getres", "clock_nanosleep", "gettimeofday", "time", "nanosleep",
        "times", "alarm", "getitimer", "setitimer", "timer_create", "timer_settime",
        "timer_gettime", "timer_getoverrun", "timer_delete", "timerfd_create", "timerfd_settime",
        "timerfd_gettime", "poll", "ppoll", "select", "pselect6", "epoll_create", "epoll_create1",
        "epoll_ctl", "epoll_wait", "epoll_pwait", "epoll_pwait2", "eventfd", "eventfd2",
        "inotify_init", "inotify_init1", "inotify_add_watch", "inotify_rm_watch", "futex",
        "futex_waitv", "set_tid_address", "set_robust_list", "get_robust_list", "rseq",
        "arch_prctl", "rt_sigaction", "rt_sigprocmask", "rt_sigreturn", "rt_sigtimedwait",
        "rt_sigpending", "rt_sigsuspend", "sigaltstack", "restart_syscall", "signalfd",
        "signalfd4", "exit", "exit_group", "wait4", "waitid", "capget"
    };
    for (unsigned int index = 0; index < sizeof(allowed) / sizeof(allowed[0]); ++index)
        add_rule(context, allowed[index], ALLOW, 0, NULL, 0);

    /* pthreads may share this process, but cannot create independent processes,
     * a new namespace, a vfork child, or a differently parented task. clone3's
     * pointer argument cannot be inspected safely; ENOSYS selects glibc's
     * legacy clone fallback, where the actual flag bits can be checked.
     */
    const uint64_t required = CLONE_THREAD | CLONE_VM | CLONE_SIGHAND;
    const uint64_t permitted = required | CLONE_FS | CLONE_FILES | CLONE_SYSVSEM |
        CLONE_SETTLS | CLONE_PARENT_SETTID | CLONE_CHILD_CLEARTID | CLONE_CHILD_SETTID;
    struct argument_comparison clone_arguments = {
        0, MASKED_EQUAL, required | ~permitted, required
    };
    add_rule(context, "clone", ALLOW, 1, &clone_arguments, 1);
    add_rule(context, "clone3", ERRNO_ACTION(ENOSYS), 0, NULL, 1);

    /* Only this thread group can receive candidate-generated signals or limits.
     * No negative/group/all-process kill and no arbitrary thread-id tkill.
     */
    struct argument_comparison self = {0, EQUAL, (uint64_t)getpid(), 0};
    struct argument_comparison zero = {0, EQUAL, 0, 0};
    add_rule(context, "kill", ALLOW, 1, &self, 1);
    add_rule(context, "tgkill", ALLOW, 1, &self, 1);
    add_rule(context, "rt_sigqueueinfo", ALLOW, 1, &self, 0);
    add_rule(context, "rt_tgsigqueueinfo", ALLOW, 1, &self, 0);
    add_rule(context, "prlimit64", ALLOW, 1, &self, 1);
    add_rule(context, "prlimit64", ALLOW, 1, &zero, 1);
    add_rule(context, "sched_setaffinity", ALLOW, 1, &self, 0);
    add_rule(context, "sched_setaffinity", ALLOW, 1, &zero, 0);
    /* Common interpreter ioctls are limited to non-authoritative terminal/file
     * queries. TIOCSTI and device-management operations remain denied.
     */
    const uint64_t ioctls[] = {0x5401, 0x5413, 0x541b, 0x5421, 0x5451, 0x5452};
    for (unsigned int index = 0; index < sizeof(ioctls) / sizeof(ioctls[0]); ++index) {
        struct argument_comparison request = {1, EQUAL, ioctls[index], 0};
        add_rule(context, "ioctl", ALLOW, 1, &request, 1);
    }
    const uint64_t prctls[] = {PR_SET_NAME, PR_GET_NAME, PR_GET_SECCOMP, PR_GET_NO_NEW_PRIVS};
    for (unsigned int index = 0; index < sizeof(prctls) / sizeof(prctls[0]); ++index) {
        struct argument_comparison option = {0, EQUAL, prctls[index], 0};
        add_rule(context, "prctl", ALLOW, 1, &option, 1);
    }
    if (filter_load(context) != 0) fail();
    filter_release(context);
    /* Removing this variable is hygiene; the kernel filter cannot be removed. */
    unsetenv("LD_PRELOAD");
}
