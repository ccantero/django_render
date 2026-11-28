function setCookie(cname, cvalue, exdays) {
    const d = new Date();
    d.setTime(d.getTime() + (exdays * 24 * 60 * 60 * 1000));
    let expires = "expires=" + d.toUTCString();
    document.cookie = cname + "=" + cvalue + ";" + expires + ";path=/";
}

function getCookie(cname) {
    let name = cname + "=";
    let ca = document.cookie.split(';');
    for (let i = 0; i < ca.length; i++) {
        let c = ca[i];
        while (c.charAt(0) == ' ') {
            c = c.substring(1);
        }
        if (c.indexOf(name) == 0) {
            return c.substring(name.length, c.length);
        }
    }
    return "";
}

function saveCalculatorAmounts(cuota, deuda) {
    try {
        localStorage.setItem("calculadora_uva_amounts", JSON.stringify({
            cuota: String(cuota),
            deuda: String(deuda)
        }));
    } catch (error) {
        return;
    }
}

function readCalculatorAmounts() {
    var stored = null;
    try {
        stored = localStorage.getItem("calculadora_uva_amounts");
    } catch (error) {
        stored = null;
    }
    if (stored) {
        try {
            var parsed = JSON.parse(stored);
            if (parsed && parsed.cuota !== undefined && parsed.cuota !== "" && parsed.deuda !== undefined && parsed.deuda !== "") {
                return {cuota: String(parsed.cuota), deuda: String(parsed.deuda)};
            }
        } catch (error) {
            stored = null;
        }
    }
    return {
        cuota: getCookie("_cuota__"),
        deuda: getCookie("_deuda__")
    };
}
