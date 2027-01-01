const API = {
    summary: "/api/summary",
    transactions: "/api/transactions",
    accounts: "/api/accounts",
    payments: "/api/payments",
    reports: "/api/reports",
    chart: "/api/chart-data",
    suspicious: "/api/suspicious"
};

let allTransactions = [];
let allAccounts = [];
let dashboardFilter = "All";
let activityChartInstance = null;


// =====================================================
// COMMON FUNCTIONS
// =====================================================

async function getData(url) {
    const response = await fetch(url);

    if (response.status === 401) {
        window.location.href = "/login";
        throw new Error("Login required");
    }

    const data = await response.json();

    if (!response.ok) {
        throw new Error(data.error || "Request failed");
    }

    return data;
}


async function postData(url, payload) {
    const csrfToken =
        document.querySelector('meta[name="csrf-token"]')?.content || "";

    const response = await fetch(url, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken
        },
        body: JSON.stringify(payload)
    });

    if (response.status === 401) {
        window.location.href = "/login";
        throw new Error("Login required");
    }

    const result = await response.json();

    if (!response.ok) {
        throw new Error(result.error || "Request failed");
    }

    return result;
}


function money(value) {
    return new Intl.NumberFormat("en-IN", {
        style: "currency",
        currency: "INR"
    }).format(Number(value) || 0);
}


function safeText(value) {
    return String(value ?? "").replace(/[&<>"']/g, char => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#039;"
    })[char]);
}


function dateText(value) {
    if (!value) return "-";

    const date = new Date(String(value).replace(" ", "T"));

    return isNaN(date.getTime())
        ? safeText(value)
        : date.toLocaleString("en-IN");
}


function showMessage(id, message, success = true) {
    const element = document.getElementById(id);

    if (!element) return;

    element.textContent = message;
    element.style.color = success ? "green" : "red";
}


function emptyRow(columns, message) {
    return `
        <tr>
            <td colspan="${columns}">
                ${safeText(message)}
            </td>
        </tr>
    `;
}


// =====================================================
// ACCOUNT MANAGEMENT
// =====================================================

async function loadAccounts() {
    const table = document.getElementById("accountsTable");

    try {
        const data = await getData(API.accounts);

        allAccounts = Array.isArray(data) ? data : [];

        // Populate transaction account dropdown.
        const select = document.getElementById("transactionAccount");

        if (select) {
            select.innerHTML =
                '<option value="">Select account</option>';

            allAccounts.forEach(account => {
                const option = document.createElement("option");

                option.value = account.account_number;

                option.textContent =
                    `${account.account_number} - ${account.customer} (Balance: ${money(account.balance)})`;

                option.dataset.customer = account.customer;
                option.dataset.balance = account.balance;

                if (account.status !== "Active") {
                    option.disabled = true;
                }

                select.appendChild(option);
            });
        }

        // Display account directory.
        if (table) {
            table.innerHTML = allAccounts.map(account => `
                <tr>
                    <td>${safeText(account.account_number)}</td>
                    <td>${safeText(account.customer)}</td>
                    <td>${safeText(account.account_type)}</td>
                    <td>${money(account.balance)}</td>
                    <td>${safeText(account.status)}</td>
                </tr>
            `).join("") || emptyRow(5, "No accounts found.");
        }

    } catch (error) {
        console.error("Account loading error:", error);

        if (table) {
            table.innerHTML = emptyRow(5, error.message);
        }
    }
}


// =====================================================
// ADD ACCOUNT
// =====================================================

const showAccountFormButton =
    document.getElementById("showAccountForm");

const accountForm =
    document.getElementById("accountForm");

if (showAccountFormButton && accountForm) {

    showAccountFormButton.addEventListener("click", () => {
        accountForm.classList.remove("hidden");

        showAccountFormButton.setAttribute(
            "aria-expanded",
            "true"
        );

        document.getElementById("accountNumber").focus();
    });


    accountForm.addEventListener("submit", async event => {
        event.preventDefault();

        const payload = {
            account_number:
                document.getElementById("accountNumber").value.trim(),

            customer:
                document.getElementById("accountCustomer").value.trim(),

            account_type:
                document.getElementById("accountType").value,

            balance:
                Number(document.getElementById("accountBalance").value)
        };

        try {
            const result = await postData(API.accounts, payload);

            showMessage(
                "accountMessage",
                result.message,
                true
            );

            accountForm.reset();
            accountForm.classList.add("hidden");

            showAccountFormButton.setAttribute(
                "aria-expanded",
                "false"
            );

            await loadAccounts();
            await loadDashboard();
            await loadActivityChart();

        } catch (error) {
            showMessage(
                "accountMessage",
                error.message,
                false
            );
        }
    });
}


// =====================================================
// SELECT ACCOUNT FOR TRANSACTION
// =====================================================

const accountSelect =
    document.getElementById("transactionAccount");

if (accountSelect) {

    accountSelect.addEventListener("change", () => {
        const option = accountSelect.selectedOptions[0];

        const customer = document.getElementById("customer");

        const balance = document.getElementById(
            "selectedAccountBalance"
        );

        if (customer) {
            customer.value = option?.dataset.customer || "";
        }

        if (balance) {
            balance.textContent = option?.value
                ? "Available balance: " + money(option.dataset.balance)
                : "";
        }
    });
}


// =====================================================
// LOAD TRANSACTIONS
// =====================================================

async function loadTransactions() {
    const table = document.getElementById("transactionsTable");

    if (!table) {
        // Dashboard still needs transaction data.
        try {
            const data = await getData(API.transactions);
            allTransactions = Array.isArray(data) ? data : [];
            updateDashboardTransactionView();
        } catch (error) {
            console.error("Transaction loading error:", error);
        }

        return;
    }

    try {
        const data = await getData(API.transactions);

        allTransactions = Array.isArray(data) ? data : [];

        renderTransactions(allTransactions);
        updateDashboardTransactionView();

    } catch (error) {
        table.innerHTML = emptyRow(7, error.message);
    }
}


function renderTransactions(records) {
    const table = document.getElementById("transactionsTable");

    if (!table) return;

    table.innerHTML = records.map(item => `
        <tr>
            <td>${dateText(item.transaction_date)}</td>
            <td>${safeText(item.transaction_id)}</td>
            <td>${safeText(item.account_number || "Legacy transaction")}</td>
            <td>${safeText(item.customer)}</td>
            <td>${safeText(item.transaction_type)}</td>
            <td>${money(item.amount)}</td>
            <td>${safeText(item.status)}</td>
        </tr>
    `).join("") || emptyRow(7, "No transactions found.");
}


function renderDashboardTransactions(records) {
    const table = document.getElementById("dashboardTransactions");

    if (!table) return;

    table.innerHTML = records.slice(0, 10).map(item => `
        <tr>
            <td>${dateText(item.transaction_date)}</td>
            <td>${safeText(item.customer)}</td>
            <td>${safeText(item.transaction_type)}</td>
            <td>${safeText(item.transaction_id)}</td>
            <td>${money(item.amount)}</td>
            <td>${safeText(item.status)}</td>
        </tr>
    `).join("") || emptyRow(6, "No transactions found.");
}


// =====================================================
// ADD TRANSACTION
// =====================================================

const transactionForm =
    document.getElementById("transactionForm");

if (transactionForm) {

    transactionForm.addEventListener("submit", async event => {
        event.preventDefault();

        const payload = {
            transaction_id:
                document.getElementById("transactionId").value.trim(),

            account_number:
                document.getElementById("transactionAccount").value,

            transaction_type:
                document.getElementById("transactionType").value,

            amount:
                Number(document.getElementById("amount").value),

            status:
                document.getElementById("status").value
        };

        try {
            const result = await postData(
                API.transactions,
                payload
            );

            showMessage(
                "transactionMessage",
                result.message,
                true
            );

            transactionForm.reset();

            document.getElementById("customer").value = "";

            document.getElementById(
                "selectedAccountBalance"
            ).textContent = "";

            await loadAccounts();
            await loadTransactions();
            await loadDashboard();
            await loadActivityChart();

        } catch (error) {
            showMessage(
                "transactionMessage",
                error.message,
                false
            );
        }
    });
}


// =====================================================
// TRANSACTION SEARCH
// =====================================================

const search =
    document.getElementById("transactionSearch");

if (search) {
    search.addEventListener("input", () => {
        const term = search.value.toLowerCase();

        const filtered = allTransactions.filter(item => {
            const text = [
                item.transaction_id,
                item.account_number,
                item.customer,
                item.transaction_type,
                item.status
            ].join(" ").toLowerCase();

            return text.includes(term);
        });

        renderTransactions(filtered);
    });
}


// =====================================================
// DASHBOARD FILTER AND SEARCH
// =====================================================

const quickSearch =
    document.getElementById("quickSearch");


function updateDashboardTransactionView() {
    const term = (quickSearch?.value || "").toLowerCase();

    const filtered = allTransactions.filter(item => {
        const matchesType =
            dashboardFilter === "All" ||
            item.transaction_type === dashboardFilter;

        const matchesText = [
            item.customer,
            item.transaction_id,
            item.account_number
        ].join(" ").toLowerCase().includes(term);

        return matchesType && matchesText;
    });

    renderDashboardTransactions(filtered);
}


if (quickSearch) {
    quickSearch.addEventListener(
        "input",
        updateDashboardTransactionView
    );
}


document.querySelectorAll(".filter-tab").forEach(button => {
    button.addEventListener("click", () => {

        document.querySelectorAll(".filter-tab").forEach(item => {
            item.classList.remove("active");
        });

        button.classList.add("active");

        dashboardFilter = button.dataset.filter || "All";

        updateDashboardTransactionView();
    });
});


// =====================================================
// SUSPICIOUS TRANSACTION CHECK
// =====================================================

const suspiciousButton =
    document.getElementById("checkSuspicious");

if (suspiciousButton) {

    suspiciousButton.addEventListener("click", async () => {
        const table = document.getElementById("suspiciousTable");

        if (!table) return;

        try {
            const records = await getData(API.suspicious);

            table.innerHTML = records.map(item => `
                <tr>
                    <td>${safeText(item.transaction_id)}</td>
                    <td>${safeText(item.account_number || "Legacy transaction")}</td>
                    <td>${safeText(item.customer)}</td>
                    <td>${money(item.amount)}</td>
                    <td>${safeText(item.status)}</td>
                    <td>${safeText(item.reason)}</td>
                </tr>
            `).join("") || emptyRow(6, "No suspicious transactions.");

        } catch (error) {
            table.innerHTML = emptyRow(6, error.message);
        }
    });
}


// =====================================================
// DASHBOARD SUMMARY
// =====================================================

async function loadDashboard() {
    try {
        const summary = await getData(API.summary);

        const setText = (id, value) => {
            const element = document.getElementById(id);

            if (element) {
                element.textContent = value;
            }
        };

        setText("totalDeposits", money(summary.total_deposits));
        setText("totalWithdrawals", money(summary.total_withdrawals));
        setText("totalTransactions", summary.total_transactions);
        setText("totalAccounts", summary.total_accounts);
        setText("totalBalance", money(summary.total_balance));
        setText("depositCount", summary.deposit_count ?? 0);
        setText("withdrawalCount", summary.withdrawal_count ?? 0);

    } catch (error) {
        console.error("Dashboard error:", error);
    }
}


// =====================================================
// PAYMENTS
// =====================================================

async function loadPayments() {
    const table = document.getElementById("paymentsTable");

    if (!table) return;

    try {
        const records = await getData(API.payments);

        table.innerHTML = records.map(payment => `
            <tr>
                <td>${dateText(payment.payment_date)}</td>
                <td>${safeText(payment.payment_id)}</td>
                <td>${safeText(payment.recipient)}</td>
                <td>${safeText(payment.method)}</td>
                <td>${money(payment.amount)}</td>
                <td>${safeText(payment.status)}</td>
            </tr>
        `).join("") || emptyRow(6, "No payments found.");

    } catch (error) {
        table.innerHTML = emptyRow(6, error.message);
    }
}


// =====================================================
// CREATE PAYMENT RECORD
// =====================================================

const paymentForm =
    document.getElementById("paymentForm");

if (paymentForm) {

    paymentForm.addEventListener("submit", async event => {
        event.preventDefault();

        const payload = {
            recipient:
                document.getElementById("recipient").value.trim(),

            method:
                document.getElementById("paymentMethod").value,

            amount:
                Number(document.getElementById("paymentAmount").value)
        };

        try {
            const result = await postData(API.payments, payload);

            showMessage(
                "paymentMessage",
                `${result.message} Reference: ${result.payment_id}`,
                true
            );

            paymentForm.reset();

            await loadPayments();
            await loadDashboard();

        } catch (error) {
            showMessage(
                "paymentMessage",
                error.message,
                false
            );
        }
    });
}


// =====================================================
// REPORTS
// =====================================================

async function loadReports() {
    const table = document.getElementById("reportsTable");

    if (!table) return;

    const period =
        document.getElementById("reportPeriod")?.value || "daily";

    try {
        const records = await getData(
            API.reports + "?period=" + encodeURIComponent(period)
        );

        table.innerHTML = records.map(row => `
            <tr>
                <td>${safeText(row.period)}</td>
                <td>${safeText(row.transaction_count)}</td>
                <td>${money(row.deposits)}</td>
                <td>${money(row.withdrawals)}</td>
            </tr>
        `).join("") || emptyRow(4, "No report data found.");

    } catch (error) {
        table.innerHTML = emptyRow(4, error.message);
    }
}


const reportPeriod =
    document.getElementById("reportPeriod");

if (reportPeriod) {
    reportPeriod.addEventListener("change", loadReports);
}


// =====================================================
// DASHBOARD CHART
// =====================================================

async function loadActivityChart() {
    const canvas = document.getElementById("activityChart");

    if (!canvas || typeof Chart === "undefined") return;

    try {
        const values = await getData(API.chart);

        if (activityChartInstance) {
            activityChartInstance.destroy();
        }

        activityChartInstance = new Chart(canvas, {
            type: "doughnut",

            data: {
                labels: ["Deposits", "Withdrawals"],

                datasets: [{
                    data: [
                        Number(values.Deposit) || 0,
                        Number(values.Withdrawal) || 0
                    ]
                }]
            },

            options: {
                responsive: true,
                maintainAspectRatio: false,

                plugins: {
                    legend: {
                        position: "bottom"
                    }
                }
            }
        });

    } catch (error) {
        console.error("Chart loading error:", error);
    }
}


// =====================================================
// APPLICATION STARTUP
// =====================================================

document.addEventListener("DOMContentLoaded", async () => {
    await loadAccounts();
    await loadTransactions();
    await loadPayments();
    await loadReports();
    await loadDashboard();
    await loadActivityChart();
});