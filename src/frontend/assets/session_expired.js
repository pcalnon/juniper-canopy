// A callback refused with 401 means the sign-in session ended (it expired, or canopy
// restarted). Without this the dashboard would keep showing its last data, silently stale.
(function() {
    var originalFetch = window.fetch;
    window.fetch = function() {
        return originalFetch.apply(this, arguments).then(function(response) {
            if (response.status === 401 && new URL(response.url).pathname.indexOf('/dashboard/') === 0) {
                window.location.assign('/login');
            }
            return response;
        });
    };
})();
