
// ---------------- SAFE DATA FROM FLASK ----------------
const categoryData = window.categoryData || {};
const monthlyExpense = window.monthlyExpense || {};
const monthlyIncome = window.monthlyIncome || {};
const forecast = window.forecast || {};
// ---------------- FALLBACKS ----------------
const safeCategory = Object.keys(categoryData).length ? categoryData : {"No Data":1};
const safeMonthly = Object.keys(monthlyExpense).length ? monthlyExpense : {"Empty":0};
const safeIncome = Object.keys(monthlyIncome).length ? monthlyIncome : {"Empty":0};
const safeForecast = Object.keys(forecast).length ? forecast : {"Now":0};

// ---------------- CHART VARIABLES ----------------
let pieChart, barChart, forecastChart;

// ---------------- GRADIENT ----------------
function createGradient(ctx, color1, color2) {
    const gradient = ctx.createLinearGradient(0, 0, 0, 300);
    gradient.addColorStop(0, color1);
    gradient.addColorStop(1, color2);
    return gradient;
}

// ---------------- RENDER CHARTS ----------------
function renderCharts() {

    // PIE CHART
    const pieCanvas = document.getElementById("pieChart");
    if (pieCanvas) {
        const ctx = pieCanvas.getContext("2d");

        if (pieChart) pieChart.destroy();

        pieChart = new Chart(ctx, {
            type: "doughnut",
            data: {
                labels: Object.keys(safeCategory),
                datasets: [{
                    data: Object.values(safeCategory),
                    backgroundColor: [
                        "#3b82f6",
                        "#ef4444",
                        "#22c55e",
                        "#facc15",
                        "#a855f7"
                    ]
                }]
            },
            options: {
                cutout: "70%",
                plugins: { legend: { display: false } }
            }
        });
    }

    // BAR CHART
    const barCanvas = document.getElementById("barChart");
    if (barCanvas) {
        const ctx = barCanvas.getContext("2d");

        if (barChart) barChart.destroy();

        const incomeGradient = createGradient(ctx, "#22c55e", "#16a34a");
        const expenseGradient = createGradient(ctx, "#ef4444", "#b91c1c");

        const months = Object.keys(safeMonthly);

        barChart = new Chart(ctx, {
            type: "bar",
            data: {
                labels: months,
                datasets: [
                    {
                        label: "Income",
                        data: months.map(m => safeIncome[m] || 0),
                        backgroundColor: incomeGradient
                    },
                    {
                        label: "Expense",
                        data: months.map(m => safeMonthly[m] || 0),
                        backgroundColor: expenseGradient
                    }
                ]
            }
        });
    }

    // FORECAST CHART
    const forecastCanvas = document.getElementById("forecastChart");
    if (forecastCanvas) {
        const ctx = forecastCanvas.getContext("2d");

        if (forecastChart) forecastChart.destroy();

        forecastChart = new Chart(ctx, {
            type: "line",
            data: {
                labels: Object.keys(safeForecast),
                datasets: [{
                    label: "Forecast",
                    data: Object.values(safeForecast),
                    borderColor: "#facc15",
                    backgroundColor: createGradient(ctx, "#facc15", "#ca8a04"),
                    fill: true,
                    tension: 0.4
                }]
            }
        });
    }
}

// ---------------- DELETE EXPENSE ----------------
function deleteExpense(id) {
    if (!confirm("Delete this expense?")) return;

    fetch(`/delete_expense/${id}`, {
        method: "POST"
    })
    .then(res => res.json())
    .then(data => {

        if (data.status === "success") {

            document.getElementById(`expense-${id}`)?.remove();

            // refresh everything
            location.reload();
        }

    })
    .catch(err => console.error("Delete error:", err));
}

// ---------------- CHAT ----------------
function toggleChat() {
    document.getElementById("chatPanel").classList.toggle("hidden");
}

async function sendMsg() {
    let msgInput = document.getElementById("msg");
    let msg = msgInput.value;

    if (!msg) return;

    let res = await fetch("/chat", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ message: msg })
    });

    let data = await res.json();

    let box = document.getElementById("chatbox");

    box.innerHTML += `<div class="user-msg">${msg}</div>`;
    box.innerHTML += `<div class="bot-msg">${data.reply}</div>`;

    msgInput.value = "";
}

// ---------------- INIT ----------------
document.addEventListener("DOMContentLoaded", () => {
    renderCharts();
});
window.deleteExpense = function(id) {
    if (!confirm("Delete this expense?")) return;

    fetch(`/delete_expense/${id}`, {
        method: "POST"
    })
    .then(res => res.json())
    .then(data => {
        if (data.status === "success") {
            const row = document.getElementById(`expense-${id}`);
            if (row) row.remove();
            location.reload();
        } else {
            alert("Delete failed");
        }
    })
    .catch(err => console.error(err));
}
window.toggleSidebar = function () {
    const sidebar = document.getElementById("sidebar");
    sidebar.classList.toggle("-translate-x-full");
}